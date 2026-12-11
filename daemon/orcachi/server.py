from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import logging
import socket
import time
from typing import Awaitable, Callable

from aiohttp import WSMsgType, web

from .agents import AgentWatcher
from .audio import STREAM_RATE, Audio, WatchStream
from .config import Config
from .errors import OrcachiError
from .orca import Orca
from .state import Dictation
from .sysutil import iface_ipv4

log = logging.getLogger("orcachi.server")

ACTION_MIN_INTERVAL_S = 0.15
FOCUS_MIN_INTERVAL_S = 0.3
HELLO_TIMEOUT_S = 5.0
MAX_FRAME_BYTES = 1 << 16
REBIND_EVERY_S = 5.0
EVENTS_TICK_S = 1.0
EVENTS_HEARTBEAT_S = 15.0
KEEPALIVE_IDLE_S = 30
KEEPALIVE_INTERVAL_S = 10
KEEPALIVE_PROBES = 3

CFG = web.AppKey("cfg", Config)
ORCA = web.AppKey("orca", Orca)
AUDIO = web.AppKey("audio", Audio)
DICTATION = web.AppKey("dictation", Dictation)
THROTTLE = web.AppKey("throttle", "Throttle")
AGENTS = web.AppKey("agents", AgentWatcher)
BACKGROUND = web.AppKey("background", set)
THROTTLE_FOCUS = web.AppKey("throttle_focus", "Throttle")

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


def compute_mood(orca_running: bool, locked: bool, dictation: str, agents: str | None = None) -> str:
    """PLAN §8.1: sleeping, listening y thinking mandan sobre lo que hacen los agentes."""
    if not orca_running or locked:
        return "sleeping"
    if dictation == "recording":
        return "listening"
    if dictation == "stopping":
        return "thinking"
    return agents or "idle"


class ArrivalStats:
    """Cuánto se atrasan los frames del reloj (20 ms cada uno): los huecos largos son cortes audibles."""

    LATE_S = 0.060

    def __init__(self) -> None:
        self.frames = 0
        self.late = 0
        self.worst = 0.0
        self._last: float | None = None

    def add(self, now: float) -> None:
        self.frames += 1
        if self._last is not None:
            gap = now - self._last
            self.worst = max(self.worst, gap)
            if gap > self.LATE_S:
                self.late += 1
        self._last = now

    def report(self) -> None:
        if self.frames:
            log.info(
                "frames del reloj: %d, con más de %d ms de atraso: %d, peor hueco: %d ms",
                self.frames, int(self.LATE_S * 1000), self.late, int(self.worst * 1000),
            )


class Throttle:
    """Deja pasar como mucho un evento cada `interval` segundos."""

    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._last = float("-inf")

    def allow(self) -> bool:
        now = time.monotonic()
        if now - self._last < self.interval:
            return False
        self._last = now
        return True


def peer_allowed(peer: str, cfg: Config) -> bool:
    try:
        ip = ipaddress.ip_address(peer)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in cfg.allow_from)


def token_ok(header: str, token: str) -> bool:
    scheme, _, supplied = header.partition(" ")
    return scheme.lower() == "bearer" and hmac.compare_digest(supplied.strip().encode(), token.encode())


@web.middleware
async def errors_mw(request: web.Request, handler: Handler) -> web.StreamResponse:
    try:
        return await handler(request)
    except OrcachiError as exc:
        return web.json_response({"error": exc.code, "detail": exc.detail}, status=exc.status)
    except web.HTTPException as exc:
        return web.json_response({"error": exc.reason.lower().replace(" ", "_")}, status=exc.status)
    except Exception:
        log.exception("error no controlado en %s %s", request.method, request.path)
        return web.json_response({"error": "internal"}, status=500)


@web.middleware
async def access_mw(request: web.Request, handler: Handler) -> web.StreamResponse:
    cfg = request.app[CFG]
    peername = request.transport.get_extra_info("peername") if request.transport else None
    peer = peername[0] if peername else ""
    if not peer_allowed(peer, cfg):
        log.warning("origen no permitido: %s", peer or "?")
        raise OrcachiError("forbidden", 403)
    if not token_ok(request.headers.get("Authorization", ""), cfg.token):
        log.warning("token inválido desde %s", peer)
        raise OrcachiError("unauthorized", 401)
    return await handler(request)


def ok(request: web.Request, **extra: object) -> web.Response:
    return web.json_response({"ok": True, "dictation": request.app[DICTATION].state, **extra})


async def toggle(request: web.Request) -> web.Response:
    await request.app[DICTATION].toggle()
    return ok(request)


async def start(request: web.Request) -> web.Response:
    await request.app[DICTATION].start()
    return ok(request)


async def stop(request: web.Request) -> web.Response:
    await request.app[DICTATION].stop()
    return ok(request)


async def focus(request: web.Request) -> web.Response:
    """El reloj eligió otro chat: se fija como foco y Orca muestra su pestaña."""
    try:
        body = await request.json()
        session = body["session"]
    except (ValueError, KeyError, TypeError):
        raise OrcachiError("bad_request", 400, 'se espera {"session": "<id>"}')
    if not isinstance(session, str):
        raise OrcachiError("bad_request", 400, "session debe ser un texto")
    if not request.app[THROTTLE_FOCUS].allow():
        raise OrcachiError("rate_limited", 429)
    orca = request.app[ORCA]
    if not await orca.is_running():
        raise OrcachiError("orca_closed", 409, "Orca no está abierto")
    if await orca.is_locked():
        raise OrcachiError("screen_locked", 409, "La notebook está bloqueada")
    watcher = request.app[AGENTS]
    await watcher.snapshot(active=True)
    agent = watcher.select(session)
    await watcher.switch(agent)
    return ok(request, focus=agent.public())


async def cancel(request: web.Request) -> web.Response:
    await request.app[DICTATION].cancel()
    return ok(request)


async def action(request: web.Request) -> web.Response:
    cfg = request.app[CFG]
    try:
        body = await request.json()
        name = body["action"]
    except (ValueError, KeyError, TypeError):
        raise OrcachiError("bad_request", 400, 'se espera {"action": "<nombre>"}')
    if not isinstance(name, str) or name not in cfg.action_names:
        raise OrcachiError("unknown_action", 400, f"acciones válidas: {', '.join(cfg.action_names)}")
    if not request.app[THROTTLE].allow():
        raise OrcachiError("rate_limited", 429)
    if not await request.app[ORCA].is_running():
        raise OrcachiError("orca_closed", 409, "Orca no está abierto")
    if await request.app[ORCA].is_locked():
        raise OrcachiError("screen_locked", 409, "La notebook está bloqueada")
    await request.app[ORCA].focus_and_send(cfg.shortcuts[name])
    return ok(request, action=name)


async def _send(ws: web.WebSocketResponse, **payload: object) -> None:
    if not ws.closed:
        try:
            await ws.send_json(payload)
        except ConnectionError:
            pass


async def _start_dictation(ws: web.WebSocketResponse, dictation: Dictation) -> bool:
    try:
        await dictation.start()
    except OrcachiError as exc:
        log.warning("no se pudo iniciar el dictado: %s", exc)
        await _send(ws, type="error", code=exc.code, detail=exc.detail)
        await ws.close()
        return False
    await _send(ws, type="state", state="recording")
    return True


def _valid_hello(raw: str) -> bool:
    try:
        hello = json.loads(raw)
    except ValueError:
        return False
    return (
        isinstance(hello, dict)
        and hello.get("type") == "hello"
        and hello.get("format") == "s16le"
        and hello.get("rate") == STREAM_RATE
        and hello.get("channels") == 1
        and hello.get("mode", "dictation") in ("dictation", "mic")
    )


async def _close_audio_session(
    ws: web.WebSocketResponse,
    stream: WatchStream,
    dictation: Dictation,
    starter: asyncio.Task[bool] | None,
    mic: bool,
    arrivals: ArrivalStats,
) -> None:
    """Cierra una sesión de audio: corta el arranque pendiente, el dictado de Orca y el audio, en ese orden."""
    if starter is not None and not starter.done():
        starter.cancel()
    if starter is not None:
        await asyncio.gather(starter, return_exceptions=True)
    if not mic:
        try:
            await dictation.stop()
        except OrcachiError as exc:
            log.warning("no pude cortar el dictado al cerrar la sesión: %s", exc)
    await stream.stop()
    arrivals.report()
    await ws.close()


async def audio_ws(request: web.Request) -> web.StreamResponse:
    """Una sesión = un dictado: hello, frames PCM, `stop`, `state idle` y cierre (PLAN §7.2).

    Con `"mode": "mic"` el reloj es solo un micrófono: el audio va a `watch_mic` mientras el dedo sigue apoyado
    y no se toca el atajo de dictado de Orca.
    """
    stream = request.app[AUDIO]
    dictation = request.app[DICTATION]
    if not isinstance(stream, WatchStream):
        raise OrcachiError("audio_unavailable", 503, "ORCACHI_AUDIO_BACKEND no es websocket")
    if stream.running:
        raise OrcachiError("busy", 409, "ya hay un reloj transmitiendo")

    ws = web.WebSocketResponse(heartbeat=15, max_msg_size=MAX_FRAME_BYTES)
    await ws.prepare(request)

    try:
        first = await ws.receive(timeout=HELLO_TIMEOUT_S)
    except asyncio.TimeoutError:
        first = None
    if first is None or first.type != WSMsgType.TEXT or not _valid_hello(first.data):
        await _send(ws, type="error", code="bad_hello", detail=f"se espera hello s16le/{STREAM_RATE}/1")
        await ws.close()
        return ws

    mic = json.loads(first.data).get("mode") == "mic"
    starter: asyncio.Task[bool] | None = None
    arrivals = ArrivalStats()
    try:
        await stream.open()
        if mic:
            await _send(ws, type="state", state="recording")
        async for msg in ws:
            if msg.type == WSMsgType.BINARY:
                if len(msg.data) % 2:
                    await _send(ws, type="error", code="bad_frame", detail="PCM s16le: largo impar")
                    break
                arrivals.add(time.monotonic())
                await stream.feed(msg.data)
                if starter is None and not mic:
                    starter = asyncio.create_task(_start_dictation(ws, dictation))
            elif msg.type == WSMsgType.TEXT:
                kind = None
                try:
                    kind = json.loads(msg.data).get("type")
                except (ValueError, AttributeError):
                    pass
                if kind == "stop":
                    if starter is not None:
                        await starter
                    if not mic:
                        await stream.flush()
                        await dictation.stop()
                    await _send(ws, type="state", state="idle")
                    break
                if kind == "cancel":
                    # Se descarta: no hay que esperar el audio pendiente, y Orca no escribe nada.
                    if starter is not None:
                        await starter
                    if not mic:
                        await dictation.cancel()
                    await _send(ws, type="state", state="idle")
                    break
    except OrcachiError as exc:
        log.warning("sesión de audio terminada: %s", exc)
        # Si el arranque ya falló, el motivo real ya se le informó al reloj y esto es solo una consecuencia.
        if not (starter is not None and starter.done() and starter.result() is False):
            await _send(ws, type="error", code=exc.code, detail=exc.detail)
    finally:
        # aiohttp cancela el handler cuando el reloj se desconecta, justo mientras corre esto. Si la limpieza se
        # cortara a la mitad, Orca quedaría grabando: por eso corre en su propia tarea, protegida de la cancelación.
        cleanup = asyncio.ensure_future(_close_audio_session(ws, stream, dictation, starter, mic, arrivals))
        request.app[BACKGROUND].add(cleanup)
        cleanup.add_done_callback(request.app[BACKGROUND].discard)
        await asyncio.shield(cleanup)
    return ws


async def status_body(app: web.Application) -> dict[str, object]:
    """Lo que ve el reloj; lo comparten GET /status y el canal /events."""
    orca, dictation = app[ORCA], app[DICTATION]
    orca_running = await orca.is_running()
    capturing = await dictation.reconcile()
    locked = await orca.is_locked()
    snap = await app[AGENTS].snapshot(active=orca_running and not locked)
    return {
        "ok": True,
        "dictation": dictation.state,
        "orca_running": orca_running,
        "orca_capturing": capturing,
        "screen_locked": locked,
        "mood": compute_mood(orca_running, locked, dictation.state, snap.mood),
        "focus": snap.focus.public() if snap.focus else None,
        "sessions": [a.session() for a in snap.sessions],
        "agents": snap.counts,
    }


async def status(request: web.Request) -> web.Response:
    return web.json_response(await status_body(request.app))


async def events_ws(request: web.Request) -> web.StreamResponse:
    """Canal persistente daemon -> reloj: manda el estado al conectar y después solo cuando cambia."""
    ws = web.WebSocketResponse(heartbeat=EVENTS_HEARTBEAT_S)
    await ws.prepare(request)
    last: dict[str, object] | None = None
    reader = asyncio.ensure_future(ws.receive())
    try:
        while not ws.closed:
            body = await status_body(request.app)
            if body != last:
                last = body
                await ws.send_json({"type": "status", **body})
            done, _ = await asyncio.wait({reader}, timeout=EVENTS_TICK_S)
            if done:
                msg = reader.result()
                if msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR):
                    break
                reader = asyncio.ensure_future(ws.receive())
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        reader.cancel()
        await ws.close()
    return ws


def build_app(
    cfg: Config, orca: Orca, audio: Audio, dictation: Dictation, agents: AgentWatcher | None = None
) -> web.Application:
    app = web.Application(middlewares=[errors_mw, access_mw])
    app[CFG], app[ORCA], app[AUDIO], app[DICTATION] = cfg, orca, audio, dictation
    app[AGENTS] = agents or AgentWatcher(cfg)
    app[BACKGROUND] = set()
    app[THROTTLE] = Throttle(ACTION_MIN_INTERVAL_S)
    app[THROTTLE_FOCUS] = Throttle(FOCUS_MIN_INTERVAL_S)
    app.router.add_post("/toggle", toggle)
    app.router.add_post("/start", start)
    app.router.add_post("/stop", stop)
    app.router.add_post("/cancel", cancel)
    app.router.add_post("/focus", focus)
    app.router.add_post("/action", action)
    app.router.add_get("/status", status)
    app.router.add_get("/audio", audio_ws)
    app.router.add_get("/events", events_ws)
    return app


async def wanted_hosts(cfg: Config) -> list[str]:
    if cfg.bind_hosts:
        return list(cfg.bind_hosts)
    ifaces = {
        "tailscale": [cfg.tailscale_iface],
        "lan": [cfg.lan_iface],
        "both": [cfg.tailscale_iface, cfg.lan_iface],
    }[cfg.network_mode]
    hosts: list[str] = []
    for iface in ifaces:
        hosts += await iface_ipv4(iface)
    return hosts


def listen_socket(host: str, port: int) -> socket.socket:
    """Socket de escucha con keepalive corto: los pares muertos (reloj que perdió la tailnet) se cierran en ~60 s.

    Sin esto el kernel espera 2 h antes de sondear, y cada reconexión del reloj deja un socket huérfano.
    Linux hereda estas opciones en los sockets aceptados.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, KEEPALIVE_IDLE_S)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, KEEPALIVE_INTERVAL_S)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, KEEPALIVE_PROBES)
        sock.bind((host, port))
        sock.listen(128)
    except OSError:
        sock.close()
        raise
    sock.setblocking(False)
    return sock


async def serve(app: web.Application) -> None:
    """Escucha solo en las IPs elegidas; si una todavía no existe, reintenta sin morir."""
    cfg = app[CFG]
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    sites: dict[str, web.SockSite] = {}
    warned: set[str] = set()
    try:
        while True:
            hosts = await wanted_hosts(cfg)
            if not hosts and "-" not in warned:
                warned.add("-")
                log.warning("sin IP en las interfaces del modo %s; reintento cada %ss", cfg.network_mode, REBIND_EVERY_S)
            for host in hosts:
                if host in sites:
                    continue
                try:
                    site = web.SockSite(runner, listen_socket(host, cfg.port))
                    await site.start()
                except OSError as exc:
                    if host not in warned:
                        warned.add(host)
                        log.warning("no pude escuchar en %s:%s (%s); reintento", host, cfg.port, exc)
                    continue
                sites[host] = site
                warned.discard("-")
                log.info("escuchando en http://%s:%s", host, cfg.port)
            await asyncio.sleep(REBIND_EVERY_S)
    finally:
        await runner.cleanup()
