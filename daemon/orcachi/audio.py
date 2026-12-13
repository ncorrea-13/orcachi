from __future__ import annotations

import asyncio
import logging
from collections import deque
from typing import Any

from .config import Config
from .errors import OrcachiError
from .sysutil import run, run_json, session_env

log = logging.getLogger("orcachi.audio")

POLL_S = 0.15
STOP_GRACE_S = 3.0
STREAM_RATE = 16000
BYTES_PER_S = STREAM_RATE * 2
# pw-cat reproduce en tiempo real: ante una ráfaga (el pre-roll de la app) el pipe se llena y drain() espera.
# El timeout solo protege de un pw-cat muerto, no de una ráfaga normal.
FEED_TIMEOUT_S = 15.0
PLAYBACK_MARGIN_S = 0.15


def audio_unavailable(detail: str) -> OrcachiError:
    return OrcachiError("audio_unavailable", 503, detail)


def pick_sink_input(items: list[dict[str, Any]], pid: int) -> dict[str, Any] | None:
    """El sink-input de nuestro scrcpy: por PID y, si PipeWire no lo informa, por nombre."""
    by_pid = [i for i in items if i.get("properties", {}).get("application.process.id") == str(pid)]
    if by_pid:
        return by_pid[0]
    by_name = [i for i in items if i.get("properties", {}).get("application.name") == "scrcpy"]
    return by_name[0] if by_name else None


def match_capture(outputs: list[dict[str, Any]], source_index: int, needles: tuple[str, ...]) -> list[dict[str, Any]]:
    """Source-outputs sobre la fuente del reloj que pertenecen a Orca (por binario o nombre)."""
    found = []
    for out in outputs:
        if out.get("source") != source_index:
            continue
        props = out.get("properties", {})
        haystack = " ".join(
            str(props.get(k, "")) for k in ("application.process.binary", "application.name")
        ).lower()
        if any(n in haystack for n in needles):
            found.append(out)
    return found


class Audio:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._proc: asyncio.subprocess.Process | None = None
        self._stderr_tail: deque[str] = deque(maxlen=15)
        self._drain: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def _pactl(self, what: str) -> list[dict[str, Any]]:
        try:
            return await run_json("pactl", "-f", "json", "list", what)
        except (RuntimeError, ValueError) as exc:
            raise audio_unavailable(f"pactl list {what}: {exc}") from exc

    async def _index_of(self, kind: str, name: str) -> int | None:
        for item in await self._pactl(kind):
            if item.get("name") == name:
                return item["index"]
        return None

    async def _find_sink_input(self) -> dict[str, Any] | None:
        if self._proc is None:
            return None
        return pick_sink_input(await self._pactl("sink-inputs"), self._proc.pid)

    async def ensure_running(self) -> None:
        async with self._lock:
            if await self._index_of("sinks", self.cfg.sink) is None:
                raise audio_unavailable(f"no existe el sink {self.cfg.sink} (¿falta 50-watchmic.conf?)")
            if await self._index_of("sources", self.cfg.source) is None:
                raise audio_unavailable(f"no existe la fuente {self.cfg.source}")
            if self.running and await self._find_sink_input():
                return
            await self._terminate()
            for attempt in (1, 2):
                await self._launch()
                try:
                    await self._wait_stream()
                    break
                except OrcachiError:
                    await self._terminate()
                    if attempt == 2 or not await self._adb_connect():
                        raise
            await self._route()
            await asyncio.sleep(self.cfg.warmup_ms / 1000)

    async def _launch(self) -> None:
        argv = ["scrcpy"]
        if self.cfg.adb_serial:
            argv += ["-s", self.cfg.adb_serial]
        argv += list(self.cfg.scrcpy_args)
        env = session_env()
        env.update(PULSE_SINK=self.cfg.sink, SDL_AUDIODRIVER="pulseaudio")
        log.info("lanzando: %s", " ".join(argv))
        self._stderr_tail.clear()
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                start_new_session=True,
            )
        except FileNotFoundError as exc:
            raise audio_unavailable("scrcpy no está instalado") from exc
        self._drain = asyncio.create_task(self._drain_stderr(self._proc))

    async def _drain_stderr(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr is not None
        async for line in proc.stderr:
            self._stderr_tail.append(line.decode(errors="replace").rstrip())

    async def _wait_stream(self) -> None:
        assert self._proc is not None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.cfg.scrcpy_startup_s
        while loop.time() < deadline:
            if self._proc.returncode is not None:
                raise audio_unavailable(f"scrcpy terminó (rc={self._proc.returncode}): {self._tail()}")
            if await self._find_sink_input():
                return
            await asyncio.sleep(POLL_S)
        raise audio_unavailable(f"scrcpy no abrió audio en {self.cfg.scrcpy_startup_s}s: {self._tail()}")

    async def _route(self) -> None:
        item = await self._find_sink_input()
        sink_index = await self._index_of("sinks", self.cfg.sink)
        if item is None or sink_index is None:
            raise audio_unavailable("no se pudo ubicar el audio de scrcpy para enrutarlo")
        if item.get("sink") == sink_index:
            return
        rc, _, err = await run("pactl", "move-sink-input", str(item["index"]), self.cfg.sink)
        if rc != 0:
            raise audio_unavailable(f"pactl move-sink-input falló: {err.strip()}")
        log.info("audio de scrcpy movido a %s", self.cfg.sink)

    async def _adb_connect(self) -> bool:
        serial = self.cfg.adb_serial
        if ":" not in serial:
            return False
        rc, out, err = await run("adb", "connect", serial, timeout=10)
        log.info("adb connect %s -> %s", serial, (out or err).strip())
        return rc == 0

    def _tail(self) -> str:
        return " | ".join(list(self._stderr_tail)[-3:]) or "sin salida"

    async def capture_streams(self) -> list[dict[str, Any]]:
        index = await self._index_of("sources", self.cfg.source)
        if index is None:
            return []
        return match_capture(await self._pactl("source-outputs"), index, self.cfg.capture_match)

    async def stop(self) -> None:
        async with self._lock:
            await self._terminate()

    async def _terminate(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None or proc.returncode is not None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), STOP_GRACE_S)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        if self._drain:
            await asyncio.gather(self._drain, return_exceptions=True)
        log.info("scrcpy detenido")


class WatchStream(Audio):
    """Audio que llega por WebSocket desde la app del reloj (Fase 2): se reproduce en el sink virtual."""

    def __init__(self, cfg: Config) -> None:
        super().__init__(cfg)
        self._pw: asyncio.subprocess.Process | None = None
        self._play_end = 0.0
        self._source_unmuted = False

    @property
    def running(self) -> bool:
        return self._pw is not None and self._pw.returncode is None

    async def open(self) -> None:
        async with self._lock:
            if self.running:
                raise OrcachiError("busy", 409, "ya hay un reloj transmitiendo")
            if await self._index_of("sinks", self.cfg.sink) is None:
                raise audio_unavailable(f"no existe el sink {self.cfg.sink} (¿falta 50-watchmic.conf?)")
            if await self._index_of("sources", self.cfg.source) is None:
                raise audio_unavailable(f"no existe la fuente {self.cfg.source}")
            rc, _, err = await run("pactl", "set-source-mute", self.cfg.source, "0")
            if rc != 0:
                raise audio_unavailable(f"pactl no pudo habilitar {self.cfg.source}: {err.strip()}")
            self._source_unmuted = True
            argv = [
                "pw-cat", "--playback", "--raw", "--target", self.cfg.sink,
                "--rate", str(STREAM_RATE), "--channels", "1", "--format", "s16",
                "--latency", f"{self.cfg.audio_latency_ms}ms", "-",
            ]
            self._stderr_tail.clear()
            self._play_end = 0.0
            try:
                self._pw = await asyncio.create_subprocess_exec(
                    *argv,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE,
                    env=session_env(),
                )
            except FileNotFoundError as exc:
                await self._set_source_muted()
                raise audio_unavailable("pw-cat no está instalado") from exc
            self._drain = asyncio.create_task(self._drain_stderr(self._pw))
            log.info("reproduciendo el audio del reloj en %s", self.cfg.sink)

    async def feed(self, chunk: bytes) -> None:
        pw = self._pw
        if pw is None or pw.returncode is not None or pw.stdin is None:
            raise audio_unavailable(f"pw-cat no está corriendo: {self._tail()}")
        try:
            pw.stdin.write(chunk)
            loop = asyncio.get_running_loop()
            self._play_end = max(self._play_end, loop.time()) + len(chunk) / BYTES_PER_S
            await asyncio.wait_for(pw.stdin.drain(), FEED_TIMEOUT_S)
        except (ConnectionError, asyncio.TimeoutError) as exc:
            raise audio_unavailable(f"no pude escribir el audio en pw-cat: {exc!r}") from exc

    async def flush(self) -> None:
        """Espera a que termine de sonar lo ya enviado: cortar antes le sacaría el final a Orca."""
        remaining = self._play_end - asyncio.get_running_loop().time()
        if remaining > 0:
            log.info("esperando %.1fs de audio pendiente antes de cortar", remaining)
            await asyncio.sleep(remaining + PLAYBACK_MARGIN_S)

    async def ensure_running(self) -> None:
        if not self.running:
            raise audio_unavailable("el reloj no está transmitiendo por /audio")

    async def stop(self) -> None:
        async with self._lock:
            pw, self._pw = self._pw, None
            try:
                if pw is not None and pw.returncode is None:
                    if pw.stdin is not None:
                        pw.stdin.close()
                    try:
                        await asyncio.wait_for(pw.wait(), STOP_GRACE_S)
                    except asyncio.TimeoutError:
                        pw.kill()
                        await pw.wait()
                    if self._drain:
                        await asyncio.gather(self._drain, return_exceptions=True)
                    log.info("audio del reloj cerrado")
            finally:
                await self._set_source_muted()

    async def _set_source_muted(self) -> None:
        if not self._source_unmuted:
            return
        rc, _, err = await run("pactl", "set-source-mute", self.cfg.source, "1")
        if rc != 0:
            log.error("pactl no pudo mutear %s: %s", self.cfg.source, err.strip())
        else:
            self._source_unmuted = False
