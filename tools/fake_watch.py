#!/usr/bin/env python3
"""Reloj simulado: prueba /audio del demonio sin la app (PLAN §7.2).

Uso:
  ORCACHI_TOKEN=... tools/fake_watch.py http://100.64.0.1:8765 audio16k.raw
  ffmpeg -i voz.wav -f s16le -ar 16000 -ac 1 audio16k.raw   # para generar el archivo

Manda PCM s16le mono 16 kHz en frames de 20 ms y a ritmo real, igual que la app.
"""

import asyncio
import json
import os
import sys
import time

import aiohttp

FRAME_BYTES = 640
FRAME_S = 0.02
TAIL_S = 0.5


async def main(base: str, path: str) -> int:
    token = os.environ["ORCACHI_TOKEN"]
    pcm = open(path, "rb").read()
    t0 = time.monotonic()

    def log(msg: str) -> None:
        print(f"[{time.monotonic() - t0:6.2f}s] {msg}", flush=True)

    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(
            base.rstrip("/") + "/audio", headers={"Authorization": f"Bearer {token}"}
        ) as ws:
            await ws.send_json({"type": "hello", "format": "s16le", "rate": 16000, "channels": 1})
            log("hello enviado")
            state: dict[str, object] = {"recording_at": None, "error": None}

            async def reader() -> None:
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = json.loads(msg.data)
                        log(f"<- {data}")
                        if data.get("state") == "recording":
                            state["recording_at"] = time.monotonic() - t0
                        if data.get("type") == "error":
                            state["error"] = data.get("code")

            read_task = asyncio.create_task(reader())
            frames = [pcm[i : i + FRAME_BYTES] for i in range(0, len(pcm) - FRAME_BYTES + 1, FRAME_BYTES)]
            frames += [b"\x00" * FRAME_BYTES] * int(TAIL_S / FRAME_S)
            sent = 0
            for frame in frames:
                if ws.closed:
                    break
                await ws.send_bytes(frame)
                sent += 1
                await asyncio.sleep(FRAME_S)
            log(f"{sent} frames enviados ({sent * FRAME_S:.1f}s de audio incluida la cola)")
            if not ws.closed:
                await ws.send_json({"type": "stop"})
                log("stop enviado")
            try:
                await asyncio.wait_for(read_task, 20)
            except asyncio.TimeoutError:
                log("el demonio no cerró la sesión en 20 s")
                return 1
            log(f"sesión cerrada; recording a los {state['recording_at']}s")
            return 1 if state["error"] else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(asyncio.run(main(*sys.argv[1:])))
