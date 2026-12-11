from __future__ import annotations

import argparse
import asyncio
import fcntl
import logging
import os
import secrets
import shutil
import signal
import sys

from .audio import Audio, WatchStream
from .config import Config, ConfigError
from .orca import Orca
from .server import build_app, serve, wanted_hosts
from .state import Dictation
from .sysutil import session_env

log = logging.getLogger("orcachi")

REQUIRED_TOOLS = ("swaymsg", "wtype", "pactl", "scrcpy", "adb", "ip", "pgrep")


def missing_tools() -> list[str]:
    return [t for t in REQUIRED_TOOLS if shutil.which(t) is None]


def acquire_lock() -> object | None:
    path = os.path.join(session_env()["XDG_RUNTIME_DIR"], "orcachi.lock")
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def make_audio(cfg: Config) -> Audio:
    return WatchStream(cfg) if cfg.audio_backend == "websocket" else Audio(cfg)


async def check(cfg: Config) -> int:
    orca = Orca(cfg.orca_app_id, cfg.orca_process, cfg.lock_processes)
    audio = make_audio(cfg)
    problems = missing_tools()
    print(f"modo de red     : {cfg.network_mode}")
    print(f"escucha en      : {', '.join(await wanted_hosts(cfg)) or '(sin IP todavía)'}:{cfg.port}")
    print(f"orígenes        : {', '.join(map(str, cfg.allow_from))}")
    print(f"audio           : {cfg.audio_backend}")
    print(f"scrcpy          : {' '.join(cfg.scrcpy_args)}  (serial: {cfg.adb_serial or 'automático'})")
    shortcuts = ", ".join(
        "{}={}".format(name, "+".join((*sc.mods, sc.key))) for name, sc in cfg.shortcuts.items()
    )
    print(f"atajos          : {shortcuts}")
    print(f"Orca abierto    : {await orca.is_running()}")
    print(f"agentes         : cada {cfg.agents_poll_seconds}s como mucho, CLI {cfg.orca_cli}, entornos: {', '.join(cfg.orca_environments) or 'solo local'}")
    print(f"pantalla bloq.  : {await orca.is_locked()}  (procesos: {', '.join(cfg.lock_processes)})")
    try:
        sink = await audio._index_of("sinks", cfg.sink)
        source = await audio._index_of("sources", cfg.source)
    except Exception as exc:
        problems.append(str(exc))
        sink = source = None
    print(f"sink {cfg.sink:<10}: {'ok' if sink is not None else 'NO EXISTE'}")
    print(f"fuente {cfg.source:<8}: {'ok' if source is not None else 'NO EXISTE'}")
    if sink is None or source is None:
        problems.append("falta el micrófono virtual (pipewire/50-watchmic.conf)")
    if problems:
        print("\nproblemas:", *problems, sep="\n  - ")
        return 1
    return 0


async def amain(cfg: Config) -> int:
    orca = Orca(cfg.orca_app_id, cfg.orca_process, cfg.lock_processes)
    audio = make_audio(cfg)
    app = build_app(cfg, orca, audio, Dictation(cfg, orca, audio))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    server = asyncio.create_task(serve(app))
    waiter = asyncio.create_task(stop.wait())
    await asyncio.wait({server, waiter}, return_when=asyncio.FIRST_COMPLETED)
    server.cancel()
    await asyncio.gather(server, return_exceptions=True)
    await audio.stop()
    log.info("demonio detenido")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="orcachi", description="Demonio de Orcachi (Fase 1)")
    parser.add_argument("--gen-token", action="store_true", help="imprime un token aleatorio y sale")
    parser.add_argument("--check", action="store_true", help="valida la configuración y el entorno, sin escuchar")
    args = parser.parse_args()

    if args.gen_token:
        print(secrets.token_urlsafe(32))
        return 0

    try:
        cfg = Config.load()
    except ConfigError as exc:
        print(f"configuración inválida:\n{exc}", file=sys.stderr)
        return 2
    logging.basicConfig(level=cfg.log_level, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    if args.check:
        return asyncio.run(check(cfg))

    missing = missing_tools()
    if missing:
        print(f"faltan herramientas en el PATH: {', '.join(missing)}", file=sys.stderr)
        return 2
    lock = acquire_lock()
    if lock is None:
        print("ya hay un demonio de orcachi corriendo en esta sesión", file=sys.stderr)
        return 1
    return asyncio.run(amain(cfg))


if __name__ == "__main__":
    sys.exit(main())
