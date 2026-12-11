<div align="center">

<img src="docs/icon.svg" width="128" alt="Orcachi icon: Orquita's face" />

**A Wear OS watch on your desk as a microphone and dictation button for Orca**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![aiohttp](https://img.shields.io/badge/aiohttp-3-2C5BB4?logo=aiohttp&logoColor=white)](https://docs.aiohttp.org)
[![Kotlin](https://img.shields.io/badge/Kotlin-2.5-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org)
[![Jetpack Compose](https://img.shields.io/badge/Jetpack_Compose-1.13-4285F4?logo=jetpackcompose&logoColor=white)](https://developer.android.com/compose)
[![Wear OS](https://img.shields.io/badge/Wear_OS-3+-4285F4?logo=wearos&logoColor=white)](https://wearos.google.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#license)

[Español](README.es.md)

</div>

---

Orcachi turns a Wear OS watch on your desk into a microphone and a dictation button for [Orca](https://github.com/stablyai/orca). Tap the watch, speak, tap again. Orca's dictation types what you said.

The watch app streams microphone audio to a daemon on your notebook. The daemon plays it into a virtual PipeWire microphone (`watch_mic`) and presses Orca's dictation shortcut at the start and end. **Orquita**, the character on the watch face, shows the state.

<p align="center"><img src="docs/estados.svg" width="680" alt="Orquita, the character on the watch: asleep, working, waiting, listening and thinking" /></p>

## Features

- **Dictation from the watch.** Tap to start, tap to stop. Audio recorded while connecting is sent first.
- **Live microphone mode.** Long press turns the watch into a microphone for the whole computer. Short tap turns it off.
- **Agent state on the face.** Orquita shows the focused chat's mood: sleeping, idle, working, waiting, listening, thinking, celebrating, error, or microphone.
- **Chat picker on the ring.** Drag around the ring or use a two-finger swipe to pick a chat. Orca switches after 0.7 s.
- **Waiting alert.** The watch buzzes twice when any agent starts waiting for you.
- **Local audio path.** 16 kHz PCM over WebSocket, over Tailscale or LAN.
- **Safe defaults.** Bearer token, source allowlist, interface binding (no `0.0.0.0`), and no key presses while the screen is locked.

## Status

Built for Wear OS 3+. Tested on a Galaxy Watch5 Pro (Wear OS 6) with Orca on Sway/Wayland.

OpenCode agent state is checked against real runs. Claude Code and Codex runs are still unchecked.

Known limits: switching works only for terminal-tab agents; Orca's visible tab is not read back; cold connections delay stop by up to 2.7 s; battery cost is not measured. Details and measurements live in [`docs/PLAN.md`](docs/PLAN.md) (Spanish).

## Quick start

You need a Sway/Wayland notebook with PipeWire, Orca, Python 3.11+ (`aiohttp`), `adb`, and Podman. The watch needs Wi-Fi and wireless debugging.

```bash
cp .env.example .env
daemon/run.sh --gen-token
$EDITOR .env
daemon/run.sh --check
daemon/run.sh
```

Then build/install the watch app, or install a release APK and configure it over adb.

Full setup: [docs/SETUP.md](docs/SETUP.md).

## Docs

- [Setup](docs/SETUP.md) / [Instalación](docs/SETUP.es.md)
- [Configuration and API](docs/REFERENCE.md) / [Configuración y API](docs/REFERENCE.es.md)
- [Development](docs/DEVELOPMENT.md) / [Desarrollo](docs/DEVELOPMENT.es.md)
- [Design notes and measurements](docs/PLAN.md) (Spanish)

## License

MIT. See [LICENSE](LICENSE).

---
_Mendoza, Argentina · Nicolás Correa ([ncorrea-13](https://github.com/ncorrea-13))_
