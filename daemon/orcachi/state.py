from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
from typing import Iterator

from .audio import Audio
from .config import Config
from .errors import OrcachiError
from .orca import Orca

log = logging.getLogger("orcachi.state")

START_CONFIRM_S = 2.0
STOP_RELEASE_S = 10.0
CANCEL_RELEASE_S = 3.0
POLL_S = 0.2


class Dictation:
    """idle -> starting -> recording -> stopping -> idle (PLAN §6.2)."""

    def __init__(self, cfg: Config, orca: Orca, audio: Audio) -> None:
        self.cfg = cfg
        self.orca = orca
        self.audio = audio
        self.state = "idle"
        self._busy = False

    @contextmanager
    def _exclusive(self) -> Iterator[None]:
        if self._busy:
            raise OrcachiError("busy", 409, f"hay una operación en curso ({self.state})")
        self._busy = True
        try:
            yield
        finally:
            self._busy = False

    async def _capturing(self) -> bool:
        return bool(await self.audio.capture_streams())

    async def _wait_capture(self, expected: bool, timeout: float) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            if await self._capturing() == expected:
                return True
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(POLL_S)

    async def start(self) -> None:
        with self._exclusive():
            await self._start()

    async def stop(self) -> None:
        with self._exclusive():
            await self._stop()

    async def cancel(self) -> None:
        with self._exclusive():
            await self._cancel()

    async def toggle(self) -> None:
        with self._exclusive():
            if self.state == "recording" or await self._capturing():
                await self._stop()
            else:
                await self._start()

    async def _start(self) -> None:
        if self.state == "recording" and await self._capturing():
            return
        self.state = "starting"
        ok = False
        try:
            if not await self.orca.is_running():
                raise OrcachiError("orca_closed", 409, "Orca no está abierto")
            if await self.orca.is_locked():
                raise OrcachiError("screen_locked", 409, "La notebook está bloqueada")
            await self.audio.ensure_running()
            await self.orca.focus_and_send(self.cfg.shortcuts["dictation"])
            if not await self._wait_capture(True, START_CONFIRM_S):
                log.warning(
                    "se mandó el atajo pero no apareció una captura de %s sobre %s",
                    "/".join(self.cfg.capture_match),
                    self.cfg.source,
                )
                raise OrcachiError(
                    "no_capture", 504, "Orca no empezó a capturar el micrófono del reloj"
                )
            ok = True
            self.state = "recording"
        finally:
            if not ok:
                self.state = "idle"
                if not self.cfg.keep_stream_open:
                    await self.audio.stop()

    async def _stop(self) -> None:
        capturing = await self._capturing()
        if self.state != "recording" and not capturing:
            if not self.cfg.keep_stream_open:
                await self.audio.stop()
            return
        self.state = "stopping"
        try:
            # Si Orca ya dejó de capturar por su cuenta, mandar el atajo la volvería a encender.
            if capturing:
                await self.orca.focus_and_send(self.cfg.shortcuts["dictation"])
            if not await self._wait_capture(False, STOP_RELEASE_S):
                log.warning("Orca no soltó la captura en %ss", STOP_RELEASE_S)
        except OrcachiError:
            self.state = "recording" if capturing else "idle"
            raise
        self.state = "idle"
        if not self.cfg.keep_stream_open:
            await self.audio.stop()

    async def _cancel(self) -> None:
        """Descarta el dictado. Escape solo se manda si Orca está capturando: sin dictado interrumpiría al agente."""
        if not await self._capturing():
            self.state = "idle"
            if not self.cfg.keep_stream_open:
                await self.audio.stop()
            return
        self.state = "stopping"
        try:
            await self.orca.focus_and_send(self.cfg.shortcuts["cancel"])
            if not await self._wait_capture(False, CANCEL_RELEASE_S):
                log.warning("Orca no soltó la captura tras cancelar en %ss", CANCEL_RELEASE_S)
        except OrcachiError:
            self.state = "recording"
            raise
        self.state = "idle"
        if not self.cfg.keep_stream_open:
            await self.audio.stop()

    async def reconcile(self) -> bool:
        """Devuelve si Orca captura ahora; corrige el estado si dictaron desde el teclado."""
        capturing = await self._capturing()
        if not self._busy:
            if self.state == "recording" and not capturing:
                log.info("la captura terminó por fuera del demonio")
                self.state = "idle"
                if not self.cfg.keep_stream_open:
                    await self.audio.stop()
            elif self.state == "idle" and capturing:
                self.state = "recording"
        return capturing
