from __future__ import annotations

import asyncio
import glob
import json
import logging
import os
from typing import Any

log = logging.getLogger("orcachi.sys")


def _sway_socket(runtime_dir: str, uid: int) -> str | None:
    candidates = glob.glob(os.path.join(runtime_dir, f"sway-ipc.{uid}.*.sock"))
    for path in sorted(candidates, key=os.path.getmtime, reverse=True):
        try:
            os.kill(int(os.path.basename(path).split(".")[2]), 0)
        except ProcessLookupError:
            continue
        except (ValueError, IndexError, PermissionError):
            pass
        return path
    return None


def session_env() -> dict[str, str]:
    """Entorno para hablar con Sway/PipeWire aunque el demonio se lance desde otra shell."""
    env = dict(os.environ)
    uid = os.getuid()
    runtime_dir = env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    if "WAYLAND_DISPLAY" not in env:
        sockets = sorted(
            p for p in glob.glob(os.path.join(runtime_dir, "wayland-*")) if not p.endswith(".lock")
        )
        if sockets:
            env["WAYLAND_DISPLAY"] = os.path.basename(sockets[0])
    swaysock = env.get("SWAYSOCK")
    if not swaysock or not os.path.exists(swaysock):
        found = _sway_socket(runtime_dir, uid)
        if found:
            env["SWAYSOCK"] = found
    return env


async def run(*argv: str, timeout: float = 5.0) -> tuple[int, str, str]:
    """Ejecuta sin shell. Devuelve (rc, stdout, stderr); 127 = no existe, 124 = timeout."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=session_env(),
        )
    except FileNotFoundError:
        return 127, "", f"{argv[0]}: no se encontró el ejecutable"
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", f"{argv[0]}: timeout de {timeout}s"
    return proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace")


async def run_json(*argv: str, timeout: float = 5.0) -> Any:
    rc, out, err = await run(*argv, timeout=timeout)
    if rc != 0:
        raise RuntimeError(f"{' '.join(argv)} falló (rc={rc}): {err.strip()}")
    return json.loads(out)


async def iface_ipv4(iface: str) -> list[str]:
    rc, out, _ = await run("ip", "-j", "-4", "addr", "show", "dev", iface)
    if rc != 0:
        return []
    try:
        return [a["local"] for link in json.loads(out) for a in link.get("addr_info", [])]
    except (ValueError, KeyError):
        return []
