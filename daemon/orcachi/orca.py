from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from .config import Shortcut
from .errors import OrcachiError
from .sysutil import run

log = logging.getLogger("orcachi.orca")

FOCUS_SETTLE_S = 0.08


def wtype_args(shortcut: Shortcut) -> list[str]:
    args: list[str] = []
    for mod in shortcut.mods:
        args += ["-M", mod]
    args += ["-k", shortcut.key]
    for mod in reversed(shortcut.mods):
        args += ["-m", mod]
    return args


def has_window(node: dict[str, Any], app_id: str) -> bool:
    """Busca la ventana en el árbol de Sway (Wayland nativo o XWayland)."""
    if node.get("app_id") == app_id:
        return True
    if (node.get("window_properties") or {}).get("class", "").lower() == app_id.lower():
        return True
    children = node.get("nodes", []) + node.get("floating_nodes", [])
    return any(has_window(child, app_id) for child in children)


class Orca:
    def __init__(self, app_id: str, process_name: str, lock_processes: tuple[str, ...] = ()) -> None:
        self.app_id = app_id
        self.process_name = process_name
        self.lock_processes = lock_processes
        self.criteria = f'[app_id="{app_id}"]'
        self._input_lock = asyncio.Lock()

    async def is_running(self) -> bool:
        rc, out, _ = await run("swaymsg", "-t", "get_tree")
        if rc == 0:
            try:
                return has_window(json.loads(out), self.app_id)
            except ValueError:
                log.warning("swaymsg devolvió un árbol ilegible")
        rc, _, _ = await run("pgrep", "-x", self.process_name)
        return rc == 0

    async def is_locked(self) -> bool:
        """Con la sesión bloqueada los atajos de wtype llegan al bloqueador y no a Orca."""
        for name in self.lock_processes:
            rc, _, _ = await run("pgrep", "-x", name)
            if rc == 0:
                return True
        return False

    async def _focus(self) -> None:
        rc, out, err = await run("swaymsg", f"{self.criteria} focus")
        try:
            results = json.loads(out) if rc == 0 else []
        except ValueError:
            results = []
        if not results or not all(r.get("success") for r in results):
            detail = (results[0].get("error") if results else err.strip()) or "swaymsg falló"
            raise OrcachiError("focus_failed", 502, detail)
        await asyncio.sleep(FOCUS_SETTLE_S)

    async def focus_and_send(self, shortcut: Shortcut) -> None:
        """Foco a Orca y atajo, en bloque: dos pedidos no se pisan el foco."""
        async with self._input_lock:
            await self._focus()
            rc, _, err = await run("wtype", *wtype_args(shortcut))
            if rc != 0:
                raise OrcachiError("focus_failed", 502, f"wtype falló: {err.strip()}")
