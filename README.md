# Orcachi

Un Galaxy Watch 5 Pro apoyado en el escritorio como micrófono, botón y cara de [Orca](https://github.com/stablyai/orca). El plan completo está en [`PLAN.md`](PLAN.md).

## Demonio (Fase 1)

Corre en la notebook, dentro de la sesión de Sway. Se configura solo con variables de entorno `ORCACHI_*`.

```sh
cp .env.example .env
daemon/run.sh --gen-token        # pegar el resultado en ORCACHI_TOKEN
$EDITOR .env                     # ORCACHI_ADB_SERIAL, ORCACHI_ALLOW_FROM, red
daemon/run.sh --check            # valida config y entorno, no escucha
daemon/run.sh                    # arranca
```

`run.sh` carga `.env`; lo que ya esté exportado en la shell tiene prioridad (`ORCACHI_PORT=9000 daemon/run.sh`). Usa `/usr/bin/python3` (necesita `aiohttp`); se cambia con `ORCACHI_PYTHON`.

Para arrancarlo con la sesión, una línea en la config de Sway:

```
exec /ruta/al/repo/daemon/run.sh
```

### API

Todas las rutas piden `Authorization: Bearer <token>` y solo aceptan orígenes de `ORCACHI_ALLOW_FROM`. El demonio escucha únicamente en la IP de la interfaz elegida, nunca en `0.0.0.0`.

| Método | Ruta | Efecto |
|---|---|---|
| `POST` | `/toggle` | empieza o termina el dictado según el estado real |
| `POST` | `/start`, `/stop` | idempotentes |
| `POST` | `/action` | `{"action": "tab.next"}`; solo acciones de la lista, máx. una cada 150 ms |
| `GET` | `/status` | `dictation`, `orca_running`, `orca_capturing`, `mood` |

Errores: `orca_closed`, `audio_unavailable`, `focus_failed`, `no_capture`, `unknown_action`, `rate_limited`, `busy`, `unauthorized`, `forbidden`.

```sh
set -a; . ./.env; set +a
curl -H "Authorization: Bearer $ORCACHI_TOKEN" http://<ip-notebook>:8765/status
```

## App del reloj (Fase 2 y 3)

Se compila dentro de un contenedor de Podman, sin instalar el SDK de Android en la notebook. Necesita en `.env`: `ORCACHI_TOKEN`, `ORCACHI_WATCH_HOSTS` y, con Tailscale, `ORCACHI_WATCH_PROXY` (ver `.env.example`).

```sh
wear-app/build.sh      # APK en wear-app/dist/orquita-debug.apk
wear-app/install.sh    # instala por adb y concede micrófono y notificaciones
```

La primera vez hay que crear los volúmenes de caché (`orcachi_gradle-cache`, `orcachi_android-sdk`, `orcachi_android-keys`); `compose.yaml` los espera como externos. Con el demonio en `ORCACHI_AUDIO_BACKEND=websocket`: tocar la cara dicta, volver a tocar corta.

La cara de Orquita está en `wear-app/.../OrquitaFace.kt`; la referencia de diseño es `estados.svg`.

## Tests

```sh
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v
```

## Red

`tools/net-check.sh` verifica la conexión notebook ↔ reloj (PLAN §5.0).
