<div align="center">

<img src="docs/icon.svg" width="128" alt="Ícono de Orcachi: la cara de Orquita" />

**Un smartwatch en el escritorio como micrófono y botón de dictado para Orca**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![aiohttp](https://img.shields.io/badge/aiohttp-3-2C5BB4?logo=aiohttp&logoColor=white)](https://docs.aiohttp.org)
[![Kotlin](https://img.shields.io/badge/Kotlin-2.5-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org)
[![Jetpack Compose](https://img.shields.io/badge/Jetpack_Compose-1.13-4285F4?logo=jetpackcompose&logoColor=white)](https://developer.android.com/compose)
[![Wear OS](https://img.shields.io/badge/Wear_OS-6-4285F4?logo=wearos&logoColor=white)](https://wearos.google.com)
[![PipeWire](https://img.shields.io/badge/PipeWire-mic_virtual-2C2C2C)](https://pipewire.org)
[![Tailscale](https://img.shields.io/badge/Tailscale-opcional-242424?logo=tailscale&logoColor=white)](https://tailscale.com)
[![Podman](https://img.shields.io/badge/Podman-build-892CA0?logo=podman&logoColor=white)](https://podman.io)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#licencia)

[English](README.md)

</div>

---

Orcachi convierte un Galaxy Watch apoyado en el escritorio en un micrófono y un botón de dictado para [Orca](https://github.com/stablyai/orca), el espacio de trabajo para agentes de código. Tocás el reloj, hablás y volvés a tocar. El dictado propio de Orca escribe lo que dijiste.

La app del reloj manda su micrófono a un demonio en tu notebook. El demonio reproduce ese audio en un micrófono virtual de PipeWire que Orca usa como entrada, y aprieta el atajo de dictado de Orca cuando empezás y cuando terminás. **Orquita**, el personaje de la cara del reloj, muestra el estado. Duerme mientras Orca está cerrado y abre los ojos de par en par mientras hablás.

El dictado funciona de punta a punta en un Galaxy Watch5 Pro. La cara sigue a tus agentes y el reloj sirve además de micrófono en vivo para toda la computadora. Las notas de diseño y las mediciones detrás de cada decisión están en [`docs/PLAN.md`](docs/PLAN.md).

<p align="center"><img src="docs/estados.svg" width="680" alt="Orquita, el personaje del reloj: dormido, trabajando, esperando, escuchando y pensando" /></p>

## Funcionalidades

- **Dictado desde el reloj:** tocá la cara para empezar y volvé a tocar para terminar. La app graba mientras conecta y manda ese audio primero, así las primeras palabras sobreviven a una conexión lenta.
- **Audio por tu propia red:** PCM de 16 kHz por WebSocket, sobre Tailscale o tu LAN. El audio queda en tus equipos.
- **La cara de Orquita:** nueve estados dibujados con `Canvas` de Compose: dormido, en reposo, trabajando, esperando, escuchando, pensando, celebrando, error y micrófono. Mientras hablás, las ondas de sonido siguen el nivel real del micrófono.
- **Gestos en reposo:** mientras te espera, Orquita se pone lentes, lee un libro, mira el celular, mira alrededor, bosteza o sigue un ritmo. Un toque interrumpe cualquiera.
- **Estado real:** el demonio informa si Orca está abierto, si la sesión está bloqueada y si Orca está capturando audio. La cara sigue ese informe.
- **El chat en la cara:** el demonio elige el chat de agente que te necesita (bloqueado o esperando), si no uno que trabaja, si no el último que terminó. La cara muestra arriba su proyecto y su título y toma su estado solo de ese chat: si elegís uno que ya terminó, Orquita no trabaja porque otro chat lo hace. El reloj vibra fuerte dos veces cuando cualquier agente, en foco o no, empieza a esperarte.
- **Elegir el chat desde el reloj:** hay un punto por sesión de agente en el aro, con el color de su estado, y la elegida muestra su proyecto y título. Arrastrá un dedo por el aro o deslizá con dos dedos para mover la elección. El bisel no hace nada a propósito. Cuando te detenés 0,7 s, Orca cambia a ese chat.
- **Modo micrófono:** mantené apretada la cara medio segundo y el reloj pasa a ser un micrófono en vivo para toda la computadora (`watch_mic` es la fuente por defecto). La cara se pone cian con un micrófono y las ondas siguen tu voz. Un toque corto lo apaga. Nunca toca ningún atajo de Orca. Si no lo apagás, el micrófono sigue abierto: buscá la cara cian.
- **Cancelar con Atrás:** el botón de atrás del reloj descarta un dictado en curso. Fuera de un dictado sale de la app como siempre.
- **Valores seguros por defecto:** el demonio revisa un token y la dirección de origen de cada pedido, y escucha solo en las IPs de las interfaces que elijas. Rechaza `0.0.0.0`. También se niega a apretar teclas con la pantalla bloqueada, porque las teclas llegarían al bloqueador y no a Orca.
- **Configuración por entorno:** los ajustes son variables `ORCACHI_*`, y [`.env.example`](.env.example) las lista.
- **Build en contenedor:** Podman compila la app del reloj, así que el equipo no necesita el SDK de Android.
- **Audio alternativo:** scrcpy por adb lleva el micrófono cuando la app no está instalada.

## Estado

| Fase | Alcance                                                      | Estado                                                                                                   |
| ---- | ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------- |
| 0    | Red y preparación de la notebook (Tailscale o LAN, mic virtual) | Hecha                                                                                                 |
| 1    | Demonio y audio por scrcpy                                   | Hecha                                                                                                    |
| 2    | App del reloj con audio propio                               | Hecha, verificada con el reloj real                                                                      |
| 3    | Cara animada y estado de los agentes                         | Hecha para OpenCode, comprobada con ejecuciones reales (`working`, `waiting`, `done`). Faltan probar ejecuciones de Claude Code y Codex |
| 4    | Navegación con gestos (arrastre por el aro, dos dedos)       | Hecha                                                                                                    |

Límites conocidos:

- Orca necesita una ventana abierta y la sesión desbloqueada. La detección del bloqueo compara nombres de proceso (`ORCACHI_LOCK_PROCESSES`). Hay tests que la cubren, pero no corrió contra una sesión bloqueada de verdad.
- El audio que la app graba mientras conecta llega de golpe y se reproduce en tiempo real. El corte tarda ese tiempo de más: de 0,2 a 0,4 s con la conexión caliente y hasta 2,7 s con la conexión en frío.
- La cara se redibuja a unos 30 fps mientras la app está abierta. No se midió el gasto de batería.
- El estado de los agentes sale de `orca agent list`. Comprobé `working`, `waiting` y `celebrating` contra una CLI simulada (`tools/fake_orca_cli.py`). Orca informa a OpenCode con un plugin que instala en su configuración (`orca-opencode-status.js`), que envía ocupado, libre y pedidos de permiso o pregunta. Leí ese plugin, pero todavía no vi pasar una ejecución real de OpenCode, Claude Code o Codex por esos estados: `tools/watch_agents.py` sirve para eso.
- Cambiar de chat solo funciona con agentes que corren en una pestaña de terminal, y el demonio no lee de vuelta la pestaña que Orca tiene a la vista: si hacés clic en otra pestaña en la notebook, los puntos del reloj no la siguen. Una elección hecha en el reloj dura 5 minutos y después la cara vuelve a la automática.
- Un arrastre circular no puede empezar en el tramo más alto del aro: el sistema lo toma por el panel que baja desde arriba. El deslizamiento con dos dedos funciona en el reloj del autor. Las pruebas automáticas cubren solo un dedo, porque adb no puede inyectar dos.
- Cada consulta a la CLI de Orca gasta unos 0,5 s de CPU. El demonio consulta solo mientras la app del reloj está abierta y reutiliza la respuesta 4 s.
- Cancelar manda un Escape suelto. Orca lo toma como "descartar el dictado" solo mientras graba, y en una terminal interrumpiría al agente. El demonio lo manda únicamente cuando ve a Orca capturando, y un dictado que termine en ese mismo instante todavía podría dejar pasar uno.

## Stack

| Capa      | Tecnología                                          |
| --------- | --------------------------------------------------- |
| Demonio   | Python 3.11+, aiohttp                               |
| Audio     | Sink y micrófono virtuales de PipeWire, `pw-cat`    |
| Teclas    | Sway (`swaymsg`) y `wtype`                          |
| App reloj | Kotlin, Jetpack Compose (`Canvas`), OkHttp          |
| Red       | Tailscale (SOCKS5 en espacio de usuario) o LAN      |
| Build     | Podman, Gradle con AGP 9                            |

Más: [`docs/PLAN.md`](docs/PLAN.md).

## Requisitos

- Una notebook con Sway sobre Wayland, con PipeWire (`pipewire-pulse`), `wtype`, `swaymsg`, `pactl`, `pw-cat`, `pgrep` y Python 3.11+ con `aiohttp`.
- Orca abierto como ventana (`app_id` de Wayland `orca`).
- Un reloj Wear OS con Wi-Fi y depuración inalámbrica. La app apunta a Wear OS 3 o posterior, y el autor la prueba en un Galaxy Watch5 Pro con Wear OS 6.
- Tailscale en la notebook, más [TailSocks](https://f-droid.org/packages/io.github.bropines.tailscaled/) en modo proxy en el reloj. La app oficial de Tailscale se cierra sola en Wear OS (ver [`PLAN.md`](PLAN.md), sección 5.0). Una LAN también sirve.
- Podman y `adb` en la notebook, para compilar e instalar la app.

## Inicio rápido

### 1. Micrófono virtual

```bash
mkdir -p ~/.config/pipewire/pipewire-pulse.conf.d
cp pipewire/50-watchmic.conf ~/.config/pipewire/pipewire-pulse.conf.d/
```

Reiniciá `pipewire-pulse` (o cerrá sesión y volvé a entrar) y comprobá que aparece `watch_mic`:

```bash
pactl list short sources
```

En Orca, abrí **Settings, Voice**, elegí **WatchMic** como micrófono y bajá un modelo de voz.

### 2. Demonio

```bash
cp .env.example .env
daemon/run.sh --gen-token   # pegar el resultado en ORCACHI_TOKEN
$EDITOR .env                # ORCACHI_ALLOW_FROM, ORCACHI_ADB_SERIAL, red
daemon/run.sh --check       # valida la config y el entorno, sin escuchar
daemon/run.sh
```

`run.sh` carga `.env`, y cualquier variable `ORCACHI_*` ya exportada en tu shell tiene prioridad. Para arrancarlo con la sesión, agregá una línea a la config de Sway:

```
exec /ruta/a/orcachi/daemon/run.sh
```

### 3. Red

**Tailscale.** Corré TailSocks en el reloj en modo proxy e iniciá sesión con una auth key con el tag `tag:orcachi-watch`. Después limitá el reloj al puerto del demonio con un grant de ACL (cambiá la IP por la de tu notebook):

```json
"tagOwners": { "tag:orcachi-watch": ["autogroup:admin"] },
"grants": [
  { "src": ["tag:orcachi-watch"], "dst": ["100.64.0.1"], "ip": ["tcp:8765"] }
]
```

Conservá tus otros grants y sacá al reloj de cualquier regla con `"src": ["*"]`. `tools/net-check.sh` prueba todo el camino: conexión directa, proxy, latencia y la ACL.

**LAN.** Definí `ORCACHI_NETWORK_MODE=lan` y `ORCACHI_ALLOW_FROM` con la dirección del reloj. En una LAN el token viaja en texto plano, así que conviene Tailscale.

### 4. App del reloj

Creá una vez los tres volúmenes de caché. El primer build baja Gradle, la plataforma del SDK y las dependencias, varios GB en total:

```bash
for v in gradle-cache android-sdk android-keys; do podman volume create orcachi_$v; done
```

Después definí `ORCACHI_TOKEN`, `ORCACHI_WATCH_HOSTS` y, con Tailscale, `ORCACHI_WATCH_PROXY` en `.env`, y compilá e instalá:

```bash
wear-app/build.sh      # APK en wear-app/dist/orquita-debug.apk
wear-app/install.sh    # instala por adb y concede micrófono y notificaciones
```

El build incrusta el token en el APK, así que mantené el APK en privado. Abrí la app y tocá la cara.

### APK ya compilado

Al pushear un tag como `v0.2.0` corre el workflow de release: prueba el demonio, compila el APK y lo adjunta a un release de GitHub. Ese APK no lleva token ni direcciones. Instalalo y pasale tu configuración por adb:

```bash
adb install -r orquita-0.2.0.apk
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115" --es token "<tu token>"
```

GitHub lo firma con su propia clave de debug, así que Android no deja actualizar un APK que compilaste en tu máquina: corré `adb uninstall com.orcachi.orquita` antes. Después concedé los permisos con `adb shell pm grant com.orcachi.orquita android.permission.RECORD_AUDIO` y lo mismo para `android.permission.POST_NOTIFICATIONS`.

## Configuración

Definilas en `.env`. El demonio las lee al arrancar, y el build de la app lee las tres variables `ORCACHI_WATCH_*`.

| Variable                                | Dónde   | Descripción                                                                                                  |
| --------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------ |
| `ORCACHI_TOKEN`                         | ambos   | Token bearer, de al menos 32 caracteres. Se genera con `daemon/run.sh --gen-token`                           |
| `ORCACHI_NETWORK_MODE`                  | demonio | `tailscale` (por defecto), `lan` o `both`                                                                    |
| `ORCACHI_PORT`                          | demonio | Puerto de escucha. Por defecto `8765`                                                                        |
| `ORCACHI_TAILSCALE_IFACE`               | demonio | Interfaz de la que el demonio toma la IP en modo `tailscale`. Por defecto `tailscale0`                       |
| `ORCACHI_LAN_IFACE`                     | demonio | Lo mismo, para el modo `lan`. Por defecto `eth0`                                                             |
| `ORCACHI_BIND_HOSTS`                    | demonio | IPs fijas donde escuchar, separadas por coma. Reemplaza a las interfaces. El demonio rechaza `0.0.0.0`       |
| `ORCACHI_ALLOW_FROM`                    | demonio | Redes de origen permitidas. Con Tailscale vale `100.64.0.0/10` por defecto; en otros modos es obligatoria    |
| `ORCACHI_AUDIO_BACKEND`                 | demonio | `scrcpy` (default del código) o `websocket`. `.env.example` define `websocket`                               |
| `ORCACHI_AUDIO_SINK`                    | demonio | Nombre del sink virtual. Por defecto `watch_sink`                                                            |
| `ORCACHI_AUDIO_LATENCY_MS`              | demonio | Colchón de reproducción hacia `watch_mic`. Por defecto `250`. El Wi-Fi del reloj entrega el audio en ráfagas (medí atrasos de hasta 190 ms) y un colchón menor pierde audio como estática. Bajalo solo si te molesta la demora |
| `ORCACHI_AUDIO_SOURCE`                  | demonio | Nombre del micrófono virtual. Por defecto `watch_mic`                                                        |
| `ORCACHI_ORCA_APP_ID`                   | demonio | `app_id` de Wayland de la ventana de Orca. Por defecto `orca`                                                |
| `ORCACHI_ORCA_PROCESS`                  | demonio | Nombre del proceso cuando no se puede consultar a Sway. Por defecto `orca-ide`                               |
| `ORCACHI_CAPTURE_MATCH`                 | demonio | Fragmentos del binario o del nombre que marcan el stream de captura de Orca. Por defecto `orca`              |
| `ORCACHI_LOCK_PROCESSES`                | demonio | Procesos que indican sesión bloqueada. Por defecto `rustlock,swaylock,hyprlock,gtklock,waylock`              |
| `ORCACHI_ORCA_CLI`                      | demonio | CLI de Orca. Por defecto `orca-ide`                                                                          |
| `ORCACHI_ORCA_ENVIRONMENTS`             | demonio | Entornos remotos de Orca a consultar también (selectores de `--environment`, separados por coma). Uno que no responde se omite |
| `ORCACHI_AGENTS_POLL_SECONDS`           | demonio | Cuánto reutiliza el demonio una consulta de agentes. Por defecto `4`, `0` apaga la función                   |
| `ORCACHI_AGENTS_RECENT_MINUTES`         | demonio | Cuánto tiempo un chat terminado sigue en la cara. Por defecto `30`                                           |
| `ORCACHI_SHORTCUT_*`                    | demonio | Atajos de Orca como `mod+mod+tecla` (`DICTATION`, `CANCEL`, `TAB_NEXT`, `TAB_PREV`, `TAB_RECENT`, `WORKTREE_UP`, `WORKTREE_DOWN`) |
| `ORCACHI_ADB_SERIAL`                    | demonio | Serial de adb del reloj. Obligatorio con el backend `scrcpy` si adb ve más de un dispositivo                 |
| `ORCACHI_SCRCPY_ARGS`                   | demonio | Argumentos del backend `scrcpy`                                                                              |
| `ORCACHI_KEEP_STREAM_OPEN`              | demonio | `1` deja scrcpy corriendo entre dictados. Por defecto `0`                                                    |
| `ORCACHI_WARMUP_MS`, `ORCACHI_SCRCPY_STARTUP_S` | demonio | Tiempo de asentamiento tras arrancar scrcpy, y cuánto esperar su audio                               |
| `ORCACHI_LOG_LEVEL`                     | demonio | Nivel de log de Python. Por defecto `INFO`                                                                   |
| `ORCACHI_PYTHON`                        | demonio | Intérprete que usa `run.sh`. Por defecto `/usr/bin/python3`, que necesita `aiohttp`                          |
| `ORCACHI_WATCH_HOSTS`                   | app     | Destinos `IP:puerto` por orden de preferencia. La app se queda con el primero que responde `/status`        |
| `ORCACHI_WATCH_PROXY`                   | app     | Proxy SOCKS5 para destinos `100.x`, por ejemplo `socks5://127.0.0.1:48115`. Vacío significa sin proxy       |
| `ORCACHI_WATCH_AUDIO_SOURCE`            | app     | `mic` (por defecto), `voice_recognition` o `unprocessed`                                                     |

Podés cambiar los destinos de la app sin recompilar:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115"
```

## API

Las rutas piden `Authorization: Bearer <token>` y una dirección de origen dentro de `ORCACHI_ALLOW_FROM`.

| Método | Ruta      | Efecto                                                                                                  |
| ------ | --------- | ------------------------------------------------------------------------------------------------------- |
| `GET`  | `/status` | `dictation`, `orca_running`, `orca_capturing`, `screen_locked`, `mood`, `focus` (el chat a mostrar), `sessions` (todas las sesiones de agentes, de la más reciente a la más vieja) y `agents` (conteos) |
| `POST` | `/action` | `{"action": "tab.next"}`. Solo las acciones de navegación configuradas, como máximo una cada 150 ms     |
| `POST` | `/stop`   | Termina un dictado                                                                                      |
| `POST` | `/cancel` | Descarta un dictado. No manda ninguna tecla si Orca no está capturando                                  |
| `POST` | `/focus`  | `{"session": "<id>"}`. Elige ese chat y pide a Orca que muestre su pestaña de terminal, como máximo una cada 300 ms |
| `POST` | `/start`, `/toggle` | Empiezan o alternan el dictado. Solo con el backend `scrcpy`, donde el audio no viene de la app |
| `GET`  | `/events` | WebSocket que empuja el cuerpo de `/status` al conectar y cada vez que cambia. Si se cae, la app reconecta |
| `GET`  | `/audio`  | WebSocket para la app del reloj (ver abajo)                                                             |

`/audio` lleva un dictado por sesión. Con `"mode":"mic"` en el hello pasa a ser una sesión de micrófono en vivo: no toca ningún atajo de Orca ni espera audio pendiente al cortar. El cliente manda `{"type":"hello","format":"s16le","rate":16000,"channels":1}`, después frames binarios de PCM de 20 ms y, tras el último audio, `{"type":"stop"}`, o `{"type":"cancel"}` para descartar el dictado. El demonio responde `{"type":"state","state":"recording"}` cuando Orca captura y `{"type":"state","state":"idle"}` cuando termina. Los errores llegan como `{"type":"error","code":...}`.

Códigos de error: `orca_closed`, `screen_locked`, `audio_unavailable`, `focus_failed`, `no_capture`, `unknown_action`, `session_not_found`, `switch_failed`, `switch_unsupported`, `rate_limited`, `busy`, `unauthorized` y `forbidden`.

## Desarrollo

```bash
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v
```

`tools/fake_watch.py` reproduce un archivo PCM crudo de 16 kHz contra `/audio`, como lo haría la app. `tools/net-check.sh` revisa la conexión entre la notebook y el reloj. `tools/watch_agents.py` imprime cada cambio de estado de los agentes de Orca tal como lo ve el demonio, y sirve para ver qué informa un agente real como OpenCode. `tools/fake_orca_cli.py` reemplaza a la CLI de Orca, para probar los estados de agentes sin correr un agente:

```bash
echo '[{"state":"waiting","repo":"proy","title":"Arreglar el test de login"}]' > /tmp/agents.json
FAKE_AGENTS_FILE=/tmp/agents.json ORCACHI_ORCA_CLI=tools/fake_orca_cli.py daemon/run.sh
```

Los builds de debug de la app pueden forzar una cara o un gesto, para sacar capturas:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood listening
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es behavior glasses
```

Estados: `sleeping`, `idle`, `working`, `waiting`, `listening`, `thinking`, `celebrating`, `error`. Gestos: `glasses`, `reading`, `phone`, `looking`, `yawn`, `beat`. Con `none` se quita cualquiera de los dos.

## Estructura del proyecto

`daemon/` (Python), `wear-app/` (proyecto Gradle) y `pipewire/` (micrófono virtual). `tools/` tiene el chequeo de red y el reloj simulado. [`estados.svg`](estados.svg) es la referencia de diseño de Orquita, y [`PLAN.md`](PLAN.md) reúne el plan, las mediciones y las decisiones.

## Acerca de

Proyecto personal, hecho para dictarle a Orca desde un reloj apoyado en el escritorio.

## Licencia

MIT - [LICENSE](LICENSE) para más información.

---

_Mendoza, Argentina · Nicolás Correa ([ncorrea-13](https://github.com/ncorrea-13))_
