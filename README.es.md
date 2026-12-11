<div align="center">

<img src="docs/icon.svg" width="128" alt="Ícono de Orcachi: la cara de Orquita" />

**Un reloj Wear OS en el escritorio como micrófono y botón de dictado para Orca**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![aiohttp](https://img.shields.io/badge/aiohttp-3-2C5BB4?logo=aiohttp&logoColor=white)](https://docs.aiohttp.org)
[![Kotlin](https://img.shields.io/badge/Kotlin-2.5-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org)
[![Jetpack Compose](https://img.shields.io/badge/Jetpack_Compose-1.13-4285F4?logo=jetpackcompose&logoColor=white)](https://developer.android.com/compose)
[![Wear OS](https://img.shields.io/badge/Wear_OS-3+-4285F4?logo=wearos&logoColor=white)](https://wearos.google.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#licencia)

[English](README.md)

</div>

---

Orcachi convierte un reloj Wear OS en el escritorio en un micrófono y un botón de dictado para [Orca](https://github.com/stablyai/orca). Tocás el reloj, hablás, volvés a tocar. El dictado de Orca escribe lo que dijiste.

La app del reloj manda el audio del micrófono a un demonio en tu notebook. El demonio lo reproduce en un micrófono virtual de PipeWire (`watch_mic`) y aprieta el atajo de dictado de Orca al empezar y al terminar. **Orquita**, el personaje de la cara del reloj, muestra el estado.

<p align="center"><img src="docs/estados.svg" width="680" alt="Orquita, el personaje del reloj: dormido, trabajando, esperando, escuchando y pensando" /></p>

## Funcionalidades

- **Dictado desde el reloj.** Tocá para empezar, tocá para cortar. El audio grabado mientras conecta se manda primero.
- **Modo micrófono en vivo.** Mantener apretado convierte el reloj en un micrófono para toda la computadora. Un toque corto lo apaga.
- **Estado de agentes en la cara.** Orquita muestra el estado del chat enfocado: dormido, en reposo, trabajando, esperando, escuchando, pensando, celebrando, error o micrófono.
- **Selector de chat en el aro.** Arrastrá por el aro o usá un gesto con dos dedos para elegir un chat. Orca cambia después de 0,7 s.
- **Aviso de espera.** El reloj vibra dos veces cuando cualquier agente empieza a esperarte.
- **Audio por tu red.** PCM de 16 kHz por WebSocket, por Tailscale o LAN.
- **Valores seguros por defecto.** Token bearer, allowlist de origen, bind por interfaz (sin `0.0.0.0`) y ninguna tecla con la pantalla bloqueada.

## Estado

Hecho para Wear OS 3+. Probado en un Galaxy Watch5 Pro (Wear OS 6) con Orca en Sway/Wayland.

El estado de agentes de OpenCode está comprobado con ejecuciones reales. Faltan comprobar ejecuciones de Claude Code y Codex.

Límites conocidos: cambiar de chat funciona solo con agentes en pestaña de terminal; el demonio no lee la pestaña visible de Orca; una conexión en frío puede retrasar el corte hasta 2,7 s; no se midió el consumo de batería. Detalles y mediciones en [`docs/PLAN.md`](docs/PLAN.md).

## Inicio rápido

Necesitás una notebook con Sway/Wayland, PipeWire, Orca, Python 3.11+ (`aiohttp`), `adb` y Podman. El reloj necesita Wi-Fi y depuración inalámbrica.

```bash
cp .env.example .env
daemon/run.sh --gen-token
$EDITOR .env
daemon/run.sh --check
daemon/run.sh
```

Después compilá/instalá la app del reloj, o instalá un APK de release y configurala por adb.

Guía completa: [docs/SETUP.es.md](docs/SETUP.es.md).

## Docs

- [Instalación](docs/SETUP.es.md) / [Setup](docs/SETUP.md)
- [Configuración y API](docs/REFERENCE.es.md) / [Configuration and API](docs/REFERENCE.md)
- [Desarrollo](docs/DEVELOPMENT.es.md) / [Development](docs/DEVELOPMENT.md)
- [Notas de diseño y mediciones](docs/PLAN.md)

## Licencia

MIT. Ver [LICENSE](LICENSE).

---
_Mendoza, Argentina · Nicolás Correa ([ncorrea-13](https://github.com/ncorrea-13))_
