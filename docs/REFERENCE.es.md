# Referencia

## Configuración

Definilas en `.env`. El demonio las lee al arrancar. El build de la app lee las variables `ORCACHI_WATCH_*`.

| Variable | Dónde | Descripción |
| --- | --- | --- |
| `ORCACHI_TOKEN` | ambos | Token bearer, de al menos 32 caracteres. Se genera con `daemon/run.sh --gen-token`. |
| `ORCACHI_NETWORK_MODE` | demonio | `tailscale` (por defecto), `lan` o `both`. |
| `ORCACHI_PORT` | demonio | Puerto de escucha. Por defecto `8765`. |
| `ORCACHI_TAILSCALE_IFACE` | demonio | Interfaz de la que el demonio toma la IP en modo `tailscale`. Por defecto `tailscale0`. |
| `ORCACHI_LAN_IFACE` | demonio | Lo mismo, para el modo `lan`. Por defecto `eth0`. |
| `ORCACHI_BIND_HOSTS` | demonio | IPs fijas donde escuchar, separadas por coma. Reemplaza a las interfaces. El demonio rechaza `0.0.0.0`. |
| `ORCACHI_ALLOW_FROM` | demonio | Redes de origen permitidas. Con Tailscale vale `100.64.0.0/10` por defecto. En otros modos es obligatoria. |
| `ORCACHI_AUDIO_BACKEND` | demonio | `scrcpy` (default del código) o `websocket`. `.env.example` define `websocket`. |
| `ORCACHI_AUDIO_SINK` | demonio | Nombre del sink virtual. Por defecto `watch_sink`. |
| `ORCACHI_AUDIO_LATENCY_MS` | demonio | Colchón de reproducción hacia `watch_mic`. Por defecto `250`. Valores menores bajan la demora pero pueden sonar como estática con Wi-Fi inestable. |
| `ORCACHI_AUDIO_SOURCE` | demonio | Nombre del micrófono virtual. Por defecto `watch_mic`. |
| `ORCACHI_ORCA_APP_ID` | demonio | `app_id` de Wayland de la ventana de Orca. Por defecto `orca`. |
| `ORCACHI_ORCA_PROCESS` | demonio | Nombre del proceso cuando no se puede consultar a Sway. Por defecto `orca-ide`. |
| `ORCACHI_CAPTURE_MATCH` | demonio | Fragmentos que marcan el stream de captura de Orca. Por defecto `orca`. |
| `ORCACHI_LOCK_PROCESSES` | demonio | Procesos que indican sesión bloqueada. Por defecto `rustlock,swaylock,hyprlock,gtklock,waylock`. |
| `ORCACHI_ORCA_CLI` | demonio | CLI de Orca. Por defecto `orca-ide`. |
| `ORCACHI_ORCA_ENVIRONMENTS` | demonio | Entornos remotos de Orca a consultar también (selectores de `--environment`, separados por coma). Uno que no responde se omite. |
| `ORCACHI_AGENTS_POLL_SECONDS` | demonio | Cuánto reutiliza el demonio una consulta de agentes. Por defecto `4`. `0` apaga la consulta. |
| `ORCACHI_AGENTS_RECENT_MINUTES` | demonio | Cuánto tiempo un chat terminado sigue en la cara. Por defecto `30`. |
| `ORCACHI_SHORTCUT_*` | demonio | Atajos de Orca como `mod+mod+tecla` (`DICTATION`, `CANCEL`, `TAB_NEXT`, `TAB_PREV`, `TAB_RECENT`, `WORKTREE_UP`, `WORKTREE_DOWN`). |
| `ORCACHI_ADB_SERIAL` | demonio | Serial de adb del reloj. Obligatorio con el backend `scrcpy` si adb ve más de un dispositivo. |
| `ORCACHI_SCRCPY_ARGS` | demonio | Argumentos extra para el backend `scrcpy`. |
| `ORCACHI_KEEP_STREAM_OPEN` | demonio | `1` deja scrcpy corriendo entre dictados. Por defecto `0`. |
| `ORCACHI_WARMUP_MS`, `ORCACHI_SCRCPY_STARTUP_S` | demonio | Tiempo de asentamiento tras arrancar scrcpy, y cuánto esperar su audio. |
| `ORCACHI_LOG_LEVEL` | demonio | Nivel de log de Python. Por defecto `INFO`. |
| `ORCACHI_PYTHON` | demonio | Intérprete que usa `run.sh`. Por defecto `/usr/bin/python3`. |
| `ORCACHI_WATCH_HOSTS` | app | Destinos `IP:puerto` por orden de preferencia. La app se queda con el primero que responde `/status`. |
| `ORCACHI_WATCH_PROXY` | app | Proxy SOCKS5 para destinos `100.x`, por ejemplo `socks5://127.0.0.1:48115`. Vacío significa sin proxy. |
| `ORCACHI_WATCH_AUDIO_SOURCE` | app | `mic` (por defecto), `voice_recognition` o `unprocessed`. |

## API

Las rutas piden `Authorization: Bearer <token>` y una dirección de origen dentro de `ORCACHI_ALLOW_FROM`.

| Método | Ruta | Efecto |
| --- | --- | --- |
| `GET` | `/status` | Devuelve `dictation`, `orca_running`, `orca_capturing`, `screen_locked`, `mood`, `focus`, `sessions` y `agents`. |
| `POST` | `/action` | Ejecuta una acción de navegación configurada (`{"action":"tab.next"}`), como máximo una cada 150 ms. |
| `POST` | `/stop` | Termina un dictado. |
| `POST` | `/cancel` | Descarta un dictado. No manda ninguna tecla si Orca no está capturando. |
| `POST` | `/focus` | Elige un chat y pide a Orca que muestre su pestaña de terminal (`{"session":"<id>"}`), como máximo una cada 300 ms. |
| `POST` | `/start`, `/toggle` | Empiezan o alternan el dictado. Solo con el backend `scrcpy`. |
| `GET` | `/events` | WebSocket que empuja el cuerpo de `/status` al conectar y cada vez que cambia. |
| `GET` | `/audio` | WebSocket para el audio del reloj. |

### Protocolo de `/audio`

Un dictado por sesión. Con `"mode":"mic"` en el hello pasa a ser una sesión de micrófono en vivo (sin atajo de Orca y sin espera de audio pendiente al cortar).

Mensajes del cliente:

1. `{"type":"hello","format":"s16le","rate":16000,"channels":1}`
2. Frames binarios de PCM de 20 ms
3. `{"type":"stop"}` después del último frame, o `{"type":"cancel"}`

Mensajes del demonio:

- `{"type":"state","state":"recording"}` cuando Orca captura
- `{"type":"state","state":"idle"}` al terminar
- `{"type":"error","code":"..."}` en errores

Códigos de error: `orca_closed`, `screen_locked`, `audio_unavailable`, `focus_failed`, `no_capture`, `unknown_action`, `session_not_found`, `switch_failed`, `switch_unsupported`, `rate_limited`, `busy`, `unauthorized`, `forbidden`.
