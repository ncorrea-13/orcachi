# Orcachi: plan de implementación

> **Orcachi** (orca + tamagotchi) convierte un **Galaxy Watch 5 Pro** (SM-R920) apoyado en el escritorio en el micrófono, el botón y la cara de **Orca**.
> **Orquita** es el personaje que vive en el reloj.
>
> Plan pensado para dárselo a un agente de código. Está ordenado por fases: cada fase tiene tareas, criterios de aceptación y lo que hay que verificar antes de seguir.

![Orquita: estados del personaje](docs/orquita-estados.svg)

## 1. Objetivo

Usar un Galaxy Watch 5 Pro, modelo SM-R920 (Wear OS, Android 16), apoyado en el escritorio y no en la muñeca, como:

1. **Micrófono** para el dictado de **Orca**, el entorno de desarrollo con agentes de stablyai (<https://github.com/stablyai/orca>).
2. **Botón de dictado:** tocás a Orquita y Orca empieza a dictar en el **último chat o panel que tenía el foco**, si Orca está abierto. Lo volvés a tocar y termina.
3. **Cara de los agentes:** Orquita refleja el estado real de los agentes de Orca. Duerme si Orca está cerrado, trabaja si hay agentes en _working_ y te mira cuando alguno te necesita.
4. **Control de navegación:** cambiar de pestaña o de workspace en Orca con el bisel, con deslizamientos o moviendo el reloj.

Restricciones:

- Todo corre en la **notebook** donde está Orca. **El homelab no participa.**
- Notebook: **Devuan con OpenRC (sin systemd)**, **Wayland con SwayFX**, **PipeWire 1.4.2** con `pipewire-pulse` (verificado: `Server Name: PulseAudio (on PipeWire 1.4.2)`) y `pw-cat` en `/usr/bin/pw-cat`.
- Reloj sin root. **Red preferida: Tailscale**, si se puede correr en el reloj (se prueba primero, §5.0). **Si no, LAN:** la notebook por `eth0` y el reloj por Wi‑Fi en la misma red.
- Atajos, host, token y mapeo de gestos se configuran sin tocar código.

## 2. Qué sabemos de Orca (revisado en el código fuente)

Revisado en `stablyai/orca`, commit `b50cef0e` (2026-12-10).

### 2.1 Dictado

| Hecho                                                                                                                                                                                                                  | Dónde está                                                          |
| ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| Acción `voice.dictation`, con default **`Mod+E`** (en Linux debería ser **Ctrl+E**). Su `scope: 'global'` significa que funciona en toda la ventana de Orca, no en todo el sistema. Se cambia en Settings → Shortcuts. | `src/shared/keybindings/definitions-core-1.ts`                      |
| Modos de dictado: `auto` (tocar o mantener), `hold` y `toggle`.                                                                                                                                                        | `src/shared/speech/dictation/dictation-shortcut-mode.ts`            |
| El dictado escribe en el **panel o campo que tiene el foco**.                                                                                                                                                          | Docs: <https://orca.dev/docs/settings> (Voice)                        |
| El micrófono se elige en Settings → Voice → Microphone. Si el dispositivo elegido no está, Orca vuelve al micrófono del sistema.                                                                                       | Docs: <https://orca.dev/docs/settings>                                |
| Los atajos se comparan por `key`, con un respaldo por `code` físico.                                                                                                                                                   | `src/shared/keybindings/input-key-identities.ts`, `matching-key.ts` |
| En Linux el ejecutable es `orca-ide` y `StartupWMClass: 'orca'`. El `app_id` en Sway debería ser `orca` (**hay que verificarlo**).                                                                                     | `config/electron-builder.config.cjs` (~L1023–1030)                  |

### 2.2 Navegación (atajos por defecto, todos se pueden cambiar)

| Acción de Orca          | Default               | Uso en Orcachi               |
| ----------------------- | --------------------- | ---------------------------- |
| `tab.nextAllTypes`      | `Mod+Shift+]`         | pestaña siguiente            |
| `tab.previousAllTypes`  | `Mod+Shift+[`         | pestaña anterior             |
| `tab.previousRecent`    | `Ctrl+Tab`            | volver a la pestaña anterior |
| `worktree.navigateUp`   | `Mod+Shift+ArrowUp`   | workspace anterior           |
| `worktree.navigateDown` | `Mod+Shift+ArrowDown` | workspace siguiente          |

Fuente: `src/shared/keybindings/definitions-core-1.ts` y `definitions-core-2.ts`.

### 2.3 Estado de los agentes (para Orquita)

- `orca agent list --json` lista las conversaciones de los agentes. Acepta el filtro `--state`, con los valores **`working`, `blocked`, `waiting` y `done`** (`src/shared/agent-status/contracts/agent-status-types.ts`).
- Campos de cada fila: `orcaSessionId`, `kind`, `agent`, `state`, `worktreeId`, `workspace`, `repo?`, `paneKey`, `title`, `lastAssistantMessage` y `updatedAt` (`src/shared/agent-conversations/agent-conversation-contracts.ts`).
- `orca status --json` confirma que la CLI se conecta con la app abierta.
- **Verificar:** la forma exacta de la salida JSON (si las filas vienen dentro de un sobre `result`) y que la CLI esté registrada en Settings → General → Orca CLI.

### 2.4 Vía descartada: la API de dictado para el celular

Orca expone `speech.dictation.start / chunk / finish / cancel`: el celular manda PCM s16le a 16 kHz en base64 y la notebook transcribe (`src/main/runtime/rpc/methods/speech/speech.ts`, `src/main/runtime/speech/runtime-mobile-dictation-controller.ts`). **La descartamos** por tres razones:

- Exige un `clientId` de dispositivo móvil emparejado (`dictation_requires_mobile_client`), con tokens de dispositivo y cifrado de punta a punta. Reimplementarlo en un reloj es caro y frágil.
- `finish` **devuelve el texto** en lugar de escribirlo en el chat que tiene el foco.
- Depende de detalles internos que pueden cambiar entre versiones.

**Decisión:** usar el dictado nativo de escritorio simulando atajos (`wtype`), con el audio entrando por un micrófono virtual, y leer el estado de los agentes con la CLI pública.

## 3. Arquitectura

```
┌──────────── Reloj: app "Orquita" ─────────────┐         ┌───────────────── Notebook (SwayFX) ─────────────────────┐
│  Cara animada (Compose Canvas)                 │  WS     │  orcachi-daemon (Python, sesión de Sway)                │
│   • tocar → dictar                             │ /events │   • estado agregado de agentes  ◀── orca agent list    │
│   • bisel / deslizar / mover → navegar         │◀──────▶ │   • acciones → swaymsg focus + wtype atajo             │
│   • vibración                                  │         │   • ¿grabando? ◀── pactl source-outputs              │
│   • (F2) AudioRecord ──────────────────────────│  WS     │   • audio → pw-cat → watch_sink                        │
│                                                │ /audio ▶│                                                         │
└────────────────────────────────────────────────┘         │  PipeWire: watch_sink ─monitor─▶ WatchMic (remap)       │
                                                           │  Orca: Voice → Microphone = WatchMic                    │
                                                           └─────────────────────────────────────────────────────────┘
```

- **Fase 0:** red (probar Tailscale en el reloj; si no anda, LAN) y preparar la notebook.
- **Fase 1:** demonio + audio por scrcpy (prototipo, se prueba con `curl`).
- **Fase 2:** app del reloj con audio propio y botón (chau ADB y scrcpy).
- **Fase 3:** Orquita, la cara animada conectada al estado real de los agentes.
- **Fase 4:** navegación con gestos (bisel y deslizamientos; el movimiento quedó fuera, ver §10).

## 4. Estructura del repo

```
orcachi/
├── PLAN.md
├── README.md
├── docs/
│   └── orquita-estados.svg         # referencia visual de los estados
├── pipewire/
│   └── 50-watchmic.conf            # pipewire-pulse.conf.d: watch_sink + WatchMic
├── daemon/                         # paquete Python "orcachi"
│   ├── pyproject.toml              # aiohttp (HTTP + WS)
│   ├── orcachi/
│   │   ├── __main__.py
│   │   ├── config.py               # ~/.config/orcachi/config.toml
│   │   ├── server.py               # rutas HTTP/WS, auth por token
│   │   ├── orca.py                 # detectar, enfocar y mandar atajos (swaymsg / wtype)
│   │   ├── agents.py               # consulta `orca agent list --json` → mood
│   │   ├── audio.py                # scrcpy (F1) / pw-cat (F2), detección de grabación (pactl)
│   │   └── state.py                # máquina de estados del dictado
│   └── tests/
├── openrc/
│   ├── orcachi-run                 # opción A: supervisor POSIX sh lanzado desde Sway
│   └── orcachi                     # opción B: servicio de usuario OpenRC (≥ 0.62)
├── tools/
│   └── net-check.sh                # pruebas de red notebook ↔ reloj (§5.0)
├── config.example.toml
└── wear-app/                       # Android Studio / Gradle, paquete com.orcachi.orquita
```

## 5. Fase 0: red y preparar la notebook

### 5.0 Red: probar Tailscale en el reloj (lo primero de todo)

**Preferencia: Tailscale. Si no anda, LAN** (notebook por `eth0`, reloj por Wi‑Fi). El resultado define `[network]` en la configuración del demonio (§6.1) y de la app (§7.1). Conviene ponerle un límite de tiempo (1–2 h): si no queda limpio, se sigue por LAN sin trabar el resto. Cambiar de modo después es solo tocar la configuración.

Por qué Tailscale: el demonio no queda expuesto en la LAN, se puede controlar con ACLs y funciona igual si la notebook o el reloj cambian de red.

#### 5.0.1 Lo que ya sabemos (investigado, 2026-12)

- **El cliente oficial de Tailscale para Android no funciona en el Galaxy Watch 5.** Se instala, pero se cierra al abrirlo con un NullPointerException en `IVpnManager.prepareVpn`: Wear OS no trae el servicio de VPN que usa el cliente. Probado con la versión 1.104.7 en un Watch 5 con Android 16 (github.com/topc-social/topc-tasks/issues/329). También falla en el Watch 6 Classic (tailscale/tailscale#12177). **Descartado.**
- **Tailware** (cliente de Tailscale para Wear OS, no oficial): es una vista previa privada temprana, firmada en modo debug, no está claro si se puede descargar públicamente y envía diagnósticos sin opción para desactivarlo. **Descartado** por decisión del usuario.
- **Cualquier cliente en modo VPN (TUN)** probablemente choque con el mismo problema que el oficial. Por eso **solo se usa modo userspace con un proxy SOCKS5 local**, que no necesita `VpnService`.
- Consecuencia para la app: Orquita se conecta **a través del proxy SOCKS5** (`proxy = socks5://127.0.0.1:<puerto>`) y apunta a la **IP `100.x` de la notebook**. No depende de MagicDNS. El sentido es siempre reloj → notebook, así que no hace falta que la notebook pueda iniciar conexiones hacia el reloj.

#### 5.0.2 Candidatos (en este orden)

| #   | Opción                                                                                                                   | Qué es                                                                                                                     | Pros                                                                                   | Contras                                                                                                                                                                                                                                                   |
| --- | ------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | **TailSocks en modo proxy** (`io.github.bropines.tailscaled`, F-Droid, BSD‑3)                                            | App de Android, no oficial, que corre `tailscaled` en userspace y ofrece un proxy SOCKS5/HTTP local **sin permiso de VPN** | Viene empaquetada, con servicio propio; acepta Headscale; tiene broadcasts para Tasker | No es oficial y la mantiene poca gente (~40★), saca versiones muy seguido, pide muchos permisos, el DNS fuera de la tailnet va a 8.8.8.8/1.1.1.1, y **nadie la probó en Wear OS**                                                                         |
| 2   | **Termux + binario oficial `tailscaled`** (arm 32 bits, de pkgs.tailscale.com) en `--tun=userspace-networking --socks5-server` | El código oficial de Tailscale corriendo como proceso dentro de Termux                                                     | Sin intermediarios: es el binario oficial; control total                               | No hay paquete de Termux (se baja el tarball oficial). Hay que mantenerlo vivo (wake-lock, Termux:Boot). MagicDNS no anda en este modo y los binarios de Go pueden tener problemas de DNS en Termux, así que se usan IPs. Tampoco hay reportes en Wear OS |
| —   | Si los dos fallan                                                                                                        | → **LAN** (§5.0.5); a futuro, **tsnet dentro de la app** (§10)                                                             |                                                                                        |                                                                                                                                                                                                                                                           |

**Herramientas para las pruebas (se instalan en los dos casos):**

- **scrcpy con video y control** (`scrcpy -s <ip_reloj:puerto>`): espeja y maneja la pantalla del reloj desde la notebook, para tipear auth keys y configuraciones con el teclado.
- **Termux en el reloj**, aunque gane TailSocks: sirve para probar con `curl --socks5-hostname`, porque el `adb shell` de Android no tiene `curl` y además no pasa por el proxy. Para trabajar cómodo, `pkg install openssh curl && sshd` y entrar desde la notebook con `ssh -p 8022 <ip_reloj>`.

**Preparación común:**

1. **Notebook:**
   - `tailscale status` → anotar la IP `100.x.y.z`.
   - En la consola de administración: crear una **auth key** (no efímera) con **tag `tag:orcachi-watch`**.
   - Agregar una regla ACL que solo permita `tag:orcachi-watch → <notebook>:8765`, así el reloj no llega a nada más.
2. **Reloj, Wi‑Fi:** dejar el Wi‑Fi siempre encendido. Si el celular está cerca, Wear OS manda el tráfico por Bluetooth a través del celular, y por ahí no se llega a la LAN ni hay conexión directa.
3. **Reloj, batería:** sacar de la optimización de batería la app que se esté probando: `adb shell dumpsys deviceidle whitelist +io.github.bropines.tailscaled` o `+com.termux`.

#### 5.0.3 Prueba 1: TailSocks en modo proxy

1. Bajar el APK **armeabi-v7a** de F-Droid (el reloj es de 32 bits: `ro.zygote=zygote32`, `abilist=armeabi-v7a,armeabi`; el arm64 no sirve), verificar el hash contra `index-v2.json` de F-Droid e instalarlo con `adb install`. Versión probada: **6.7.1** (`io.github.bropines.tailscaled_6070101.apk`). **Anotar la versión y fijarla**: sin actualizaciones automáticas, y con la búsqueda de actualizaciones apagada en sus ajustes.
2. Abrirla con scrcpy. Iniciar sesión con la auth key si la app lo permite. Si no, con el QR o la URL desde el celular o la notebook. Hostname: la app toma `sm-r920` por defecto; se puede renombrar en la consola de Tailscale.
3. Elegir **modo proxy, no VPN**. Anotar el puerto del SOCKS5. **Comprobar que no pida permiso de VPN.**
4. Si tiene opción de arrancar al prender el reloj, activarla. Si no, anotarlo (se resuelve con su broadcast para Tasker o abriéndola a mano).

#### 5.0.4 Prueba 2: Termux + `tailscaled` oficial (si la 1 falla o no convence)

En Termux (por SSH desde la notebook):

```sh
pkg install curl tar termux-api
mkdir -p ~/ts && cd ~/ts
# Bajar el tarball estático arm (32 bits) de pkgs.tailscale.com/stable (tailscale_<versión>_arm.tgz) y verificar su SHA-256
tar xzf tailscale_*_arm.tgz --strip-components=1
./tailscaled --tun=userspace-networking \
  --state="$HOME/ts/tailscaled.state" --socket="$HOME/ts/tailscaled.sock" \
  --port 41641 --socks5-server=127.0.0.1:1055 >"$HOME/ts/tailscaled.log" 2>&1 &
./tailscale --socket="$HOME/ts/tailscaled.sock" up --auth-key=tskey-… --hostname=orcachi-watch
termux-wake-lock
```

Para que arranque solo:

- instalar **Termux:Boot** (mismo origen que Termux) y crear `~/.termux/boot/10-tailscaled` con el `termux-wake-lock` y el `tailscaled … &` de arriba. El estado se guarda, así que no hace falta repetir `up`;
- abrir Termux:Boot una vez, para que Android le permita arrancar al encender.

#### 5.0.5 Verificación (igual para las dos pruebas)

1. **Notebook:**
   - `tailscale status` → `orcachi-watch` aparece online;
   - `tailscale ping orcachi-watch` → tiene que responder **direct** (por la LAN), no por un relay DERP.
2. **Reloj → notebook por el proxy:**
   - En la notebook: `python3 -m http.server 8765 --bind 100.x.y.z`.
   - En Termux, en el reloj: `curl --socks5-hostname 127.0.0.1:<puerto> http://100.x.y.z:8765/` → tiene que devolver el listado del servidor.
   - Medir la latencia: `curl -w '%{time_total}\n' -o /dev/null -s --socks5-hostname …` cinco veces; debería dar < 100 ms en directo.
3. **Estabilidad:**
   - con el reloj en el cargador y la pantalla apagada 30 min, repetir el punto 2;
   - reiniciar el reloj y comprobar que vuelve solo (sin abrir nada) o, como mucho, abriendo la app una vez;
   - repetirlo todo con el celular cerca (preparación, paso 2).
4. **Efectos secundarios:** las notificaciones del celular siguen llegando y `adb connect` sigue funcionando por la LAN.

**Criterio de "Tailscale OK":** conexión **directa**, el proxy responde en < 100 ms, sobrevive 30 min con la pantalla apagada y vuelve después de reiniciar el reloj. Si se cumple: `network.mode = "tailscale"`, con `proxy = socks5://127.0.0.1:<puerto>` en la app. Si no: `network.mode = "lan"`.

**Anotar para la configuración:** el ganador (TailSocks o Termux) con su versión, el puerto del SOCKS5, la IP `100.x` de la notebook y la IP LAN de la notebook en `eth0`.

#### 5.0.6 Si se usa LAN

- Reservar por DHCP la IP del reloj y la de la notebook (`eth0`).
- Comprobar que el router **no tenga aislamiento de clientes** de Wi‑Fi hacia la red cableada (si está, `adb shell ping <ip_eth0>` falla).
- Firewall en la notebook: permitir `tcp/8765` solo desde la IP del reloj (nftables o iptables, el que uses, persistido con su servicio de OpenRC).
- La app va sin `proxy`, con `hosts = ["<ip_eth0>:8765"]`.

`tools/net-check.sh` (notebook) automatiza lo que se puede: `tailscale status`/`ping`, el servidor de prueba, `curl` por SSH a Termux en el reloj y un resumen de qué modo pasó.

### 5.1 Micrófono virtual permanente

Tiene que existir siempre, porque si falta, Orca vuelve al micrófono del sistema.

`~/.config/pipewire/pipewire-pulse.conf.d/50-watchmic.conf`:

```
pulse.cmd = [
  { cmd = "load-module" args = "module-null-sink sink_name=watch_sink rate=48000 channels=1 sink_properties=device.description=WatchSink" }
  { cmd = "load-module" args = "module-remap-source master=watch_sink.monitor source_name=watch_mic source_properties=device.description=WatchMic" }
]
```

Después: reiniciar PipeWire tal como lo lanza tu sesión (en Devuan no hay `systemctl --user`). Lo más simple es cerrar la sesión de Sway y volver a entrar. Si lo lanzás a mano, `pkill -x pipewire-pulse` y volver a ejecutarlo.

**Aceptación:**

- `pactl list short sources | grep watch_mic` muestra el dispositivo, y sigue apareciendo después de reiniciar la sesión.
- **Verificar:** que WatchMic aparezca en Orca (Settings → Voice → Microphone). Si no aparece, crear la fuente como nodo nativo de PipeWire (`support.null-audio-sink` con `media.class = Audio/Source/Virtual`) y documentar cuál funcionó.

### 5.2 Configurar Orca

1. Settings → Voice: habilitar el dictado y bajar un modelo (recomendado: Parakeet TDT v3, multilingüe; se puede comparar con Whisper Tiny). **Microphone = WatchMic**.
2. Dictation mode: **Toggle** (o Auto).
3. Settings → Shortcuts: anotar los atajos reales de Dictation y de navegación (§2.2). Si alguno choca o falla con `wtype` (ver §11), cambiarlo por uno sin signos de puntuación, por ejemplo `Ctrl+Alt+F9`.
4. Settings → General → **Orca CLI**: registrarla y comprobar que `orca status --json` responda.

### 5.3 Identificar la ventana en Sway

```bash
swaymsg -t get_tree | jq -r '.. | objects | select(.app_id? or .window_properties?.class?) | "\(.app_id) \(.window_properties.class // "")  \(.name)"' | grep -i orca
```

Usar `[app_id="orca"]` (Wayland nativo) o `[class="orca"]` (XWayland), según lo que aparezca.

### 5.4 Dependencias

`wtype`, `jq`, `pactl`, `pw-cat` (ya están), `scrcpy` ≥ 3.2 y `adb` (solo para la Fase 1), Python ≥ 3.11 con `aiohttp`, y la CLI de Orca.

**Verificado en esta notebook (2026-12-11):**

- **La CLI de Orca se llama `orca-ide`.** `/usr/bin/orca` es el lector de pantalla de GNOME: no se debe ejecutar por error. Donde el plan dice `orca status`, `orca agent list`, etc., usar `orca-ide`.
- `orca-ide status --json` responde, pero con la app cerrada da `app.running: false`. Hay que abrir Orca antes del §5.2.
- `aiohttp` (3.11.16) está solo en `/usr/bin/python3` (3.13.5), no en el Python de mise. El demonio usa el del sistema o un venv propio.
- Una shell sin sesión gráfica puede no tener `XDG_RUNTIME_DIR`; `pactl` falla con "Connection refused" aunque PipeWire corra. Definirlo como `/run/user/<uid>` (en el servicio de OpenRC ya está en `rc_env_allow`, §6.7).
- Micrófono virtual (§5.1): `watch_sink` y `watch_mic` probados con un tono (pico de entrada = pico de salida). Falta confirmar que persisten tras reiniciar la sesión.

### 5.5 Primera prueba: calidad del micrófono

Antes de escribir código: pasar el audio del reloj con scrcpy (§6.3) → Orca, Settings → Voice → **Test**, hablándole al reloj a 30–50 cm. Comparar `--audio-source=mic-voice-recognition`, `mic` y `mic-unprocessed`. **Si ninguna sirve, el proyecto se frena acá.**

**Resultado (2026-12-11, Galaxy Watch 5 Pro, reloj a 30–50 cm):** el dictado de Orca (Parakeet TDT v3, ya instalado, con Microphone = WatchMic) **anda bien con `--audio-source=mic`**. El proyecto sigue.

| Fuente | Piso de ruido | Voz | Relación | Pico |
|---|---|---|---|---|
| `mic` | -67,6 dB | -20,7 dB | 46,9 dB | -3,7 dB |
| `mic-unprocessed` | -65,0 dB | -32,6 dB | 32,3 dB | -14,4 dB |
| `mic-voice-recognition` | -54,8 dB | -31,5 dB | 23,2 dB | -15,3 dB |

- Las otras dos fuentes se midieron pero no se probaron en Orca. Usar `mic` por defecto; `scrcpy_args` queda configurable.
- **`PULSE_SINK=watch_sink` no alcanzó en esta notebook:** scrcpy salió por los auriculares. Hay que mover el `sink-input` después de lanzarlo: `pactl move-sink-input <id> watch_sink` (§6.3 ya lo prevé como respaldo; acá es el camino normal).
- Para lanzar scrcpy desde una shell sin sesión gráfica hacen falta `WAYLAND_DISPLAY` y `XDG_RUNTIME_DIR`; con `--no-video` igual intenta abrir una ventana si falta `--no-playback` o el display.

## 6. Fase 1: demonio + audio por scrcpy (prototipo)

### 6.1 Configuración

> **Decisión (2026-12-11):** la configuración va por **variables de entorno `ORCACHI_*`**, no por TOML. Se cargan desde `.env` (fuera de git) y la plantilla versionada es `.env.example`; el listado completo y los defaults están en `daemon/orcachi/config.py`. El bloque de abajo queda como referencia de qué se configura. Diferencias: `sway_criteria` se reemplazó por `ORCACHI_ORCA_APP_ID` (`orca`), no hay `cli` (el demonio no llama a la CLI hasta la Fase 3, y esa CLI se llama `orca-ide`), la fuente por defecto es `mic` y no `mic-voice-recognition` (§5.5), y `ORCACHI_ADB_SERIAL` es obligatorio si adb ve más de un dispositivo.

```toml
[network]
mode = "tailscale"        # tailscale | lan | both  (resultado de §5.0)
tailscale_iface = "tailscale0"
lan_iface = "eth0"
# Orígenes permitidos (además del token). Tailscale: la IP 100.x del reloj o 100.64.0.0/10. LAN: la IP reservada del reloj.
allow_from = ["100.64.0.0/10"]

[server]
port = 8765
token = "CAMBIAR-por-un-token-largo"
# El demonio escucha solo en la IP de las interfaces del modo elegido (nunca en 0.0.0.0).
# Si tailscale0 todavía no tiene IP al arrancar la sesión, reintentar cada 5 s sin fallar.

[orca]
sway_criteria = '[app_id="orca"]'      # según §5.3
process_name  = "orca-ide"
cli = "orca"
dictation_mode = "toggle"               # toggle | hold
agents_poll_seconds = 2

# Atajos en formato wtype: modificadores + keysym. Todos los cambia el usuario.
[shortcuts]
dictation       = { mods = ["ctrl"], key = "e" }
"tab.next"      = { mods = ["ctrl", "shift"], key = "bracketright" }
"tab.prev"      = { mods = ["ctrl", "shift"], key = "bracketleft" }
"tab.recent"    = { mods = ["ctrl"], key = "Tab" }
"worktree.up"   = { mods = ["ctrl", "shift"], key = "Up" }
"worktree.down" = { mods = ["ctrl", "shift"], key = "Down" }

[audio]
backend = "scrcpy"                      # scrcpy (F1) | websocket (F2)
sink = "watch_sink"
source = "watch_mic"
scrcpy_args = ["--no-video", "--no-window", "--no-control",
               "--audio-source=mic-voice-recognition", "--audio-codec=raw",
               "--audio-buffer=50"]
adb_serial = ""
keep_stream_open = false
warmup_ms = 1500
```

### 6.2 API HTTP

Todas las rutas requieren `Authorization: Bearer <token>`. Las respuestas son JSON.

| Método | Ruta               | Efecto                                                                                     |
| ------ | ------------------ | ------------------------------------------------------------------------------------------ |
| `POST` | `/toggle`          | Si está idle empieza a dictar; si está grabando, termina                                   |
| `POST` | `/start` · `/stop` | Empieza o termina (sin efecto si ya estaba en ese estado)                                  |
| `POST` | `/action`          | Body `{"action": "tab.next"}`. Solo acepta las acciones de `[shortcuts]` (sin `dictation`) |
| `GET`  | `/status`          | `{"dictation": "...", "orca_running": bool, "orca_capturing": bool, "mood": "..."}`        |
| `WS`   | `/events`          | Canal persistente con el reloj (Fase 3)                                                    |
| `WS`   | `/audio`           | Audio del reloj (Fase 2)                                                                   |

Errores: `orca_closed`, `audio_unavailable`, `focus_failed`, `unknown_action`.
Estados del dictado: `idle` → `starting` → `recording` → `stopping` → `idle`.

### 6.3 Lógica de `start`

1. **¿Orca está abierto?** `swaymsg -t get_tree` con el criterio de §5.3 (como alternativa, `pgrep -x orca-ide`). Si no está → `orca_closed`.
2. **Asegurar el audio (scrcpy):** si no está corriendo, lanzarlo con `PULSE_SINK=watch_sink SDL_AUDIODRIVER=pulseaudio` y `scrcpy_args`. Esperar a que aparezca su `sink-input` (`pactl -f json list sink-inputs`) o a que pase `warmup_ms`. Si quedó en otro sink, moverlo con `pactl move-sink-input <id> watch_sink`. Si scrcpy no arranca, hacer `adb connect` una vez y reintentar; si sigue fallando → `audio_unavailable`.
3. **Foco:** `swaymsg '<criterio> focus'` y esperar ~80 ms.
4. **Atajo:** `wtype -M ctrl -k e -m ctrl`, armado desde `[shortcuts].dictation`.
5. **Confirmar:** hasta 2 s de polling con `pactl -f json list source-outputs`, buscando una captura de Orca sobre `watch_mic`. Si aparece → `recording`; si no → volver a `idle` y dejarlo en el log.

**Resultado de la prueba real (2026-12-11, `/start` → hablar 12 s → `/stop`, con Orca en Settings → Voice):**

- `/start` tardó 4,75 s en frío (scrcpy + enrutado + warmup de 1,5 s) y devolvió `recording`; el atajo `Ctrl+E` activó el dictado de Orca.
- La captura de Orca en PipeWire se ve como `application.name = "Orca"`, `application.process.binary = "orca-ide"`, `media.name = "RecordStream"`. **`ORCACHI_CAPTURE_MATCH=orca` es correcto.**
- `/stop` devolvió `idle`, la captura se soltó y scrcpy se cerró solo. No quedaron procesos.
- En pantalla apareció el overlay de dictado de Orca con el texto transcripto en vivo (la cola de lo dicho al reloj).
- **Sin verificar:** a dónde va el texto final cuando hay un campo enfocado (en esta prueba no había ninguno), y `/action` y `/toggle` contra Orca real (solo están cubiertos por los tests con un Orca falso).

### 6.4 Lógica de `stop`

1. Foco a Orca y volver a mandar el atajo (en modo toggle).
2. Esperar a que Orca suelte la captura de `watch_mic` (timeout ~10 s, porque termina de transcribir).
3. Si `keep_stream_open = false`, cerrar scrcpy **después** de eso, para no cortar las últimas palabras.

### 6.5 Lógica de `/action`

Foco a Orca (si está cerrado → `orca_closed`) y mandar el atajo configurado. Hay que limitar la frecuencia: como mucho una acción cada 150 ms, para que un gesto que se dispara varias veces no salte cinco pestañas de golpe.

### 6.6 Modo hold (opcional)

`start` manda `wtype -M ctrl -P e` (presionar sin soltar) y `stop` manda `wtype -p e -m ctrl`. **Verificar** que `wtype` mantenga la tecla apretada entre dos llamadas separadas. Si no funciona, quedarse con el modo toggle.

### 6.7 Arranque en Devuan con OpenRC (sin systemd)

> **Decisión (2026-12-11):** por ahora el demonio se corre como **script**, con `daemon/run.sh` (carga `.env`, usa `/usr/bin/python3` y resuelve solo `XDG_RUNTIME_DIR`, `WAYLAND_DISPLAY` y `SWAYSOCK`). No se implementa el servicio de OpenRC ni `openrc/`; esta sección queda como referencia para cuando se quiera arrancar solo con la sesión. El demonio ya evita instancias duplicadas con un lock en `$XDG_RUNTIME_DIR/orcachi.lock`.

La notebook usa **Devuan con OpenRC**. El demonio **no puede ser un servicio de sistema** (`/etc/init.d`), porque necesita la sesión de Sway del usuario (`SWAYSOCK`, `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR`) y su PipeWire, y un servicio de sistema arranca como root al bootear, antes de que exista la sesión. Por eso arranca **con la sesión de Sway**. Hay dos opciones: la A es la predeterminada y la B solo aplica si tu OpenRC soporta servicios de usuario.

Primero, comprobar la versión: `openrc --version`. **Los servicios de usuario existen desde OpenRC 0.62.**

#### Opción A (predeterminada): `exec` de Sway + supervisor en `sh`

Funciona con cualquier versión de OpenRC y no depende del sistema de init.

`~/.local/bin/orcachi-run` (repo: `openrc/orcachi-run`, `chmod +x`):

```sh
#!/bin/sh
# Supervisor de Orcachi para la sesión de Sway: una sola instancia, reinicio con espera creciente, log a archivo.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/orcachi.lock"
flock -n 9 || exit 0                      # ya corre (por ejemplo, después de `swaymsg reload`)

LOG="${XDG_STATE_HOME:-$HOME/.local/state}/orcachi/orcachi.log"
mkdir -p "$(dirname "$LOG")"
delay=1
while :; do
  t0=$(date +%s)
  "$HOME/.local/bin/orcachi" >>"$LOG" 2>&1
  code=$?
  swaymsg -t get_version >/dev/null 2>&1 || exit 0     # se cerró la sesión de Sway: salir
  [ $(( $(date +%s) - t0 )) -gt 60 ] && delay=1        # estuvo estable: volver a la espera mínima
  echo "$(date -Iseconds) orcachi salió ($code), reinicio en ${delay}s" >>"$LOG"
  sleep "$delay"
  [ "$delay" -lt 30 ] && delay=$(( delay * 2 ))
done
```

En `~/.config/sway/config`:

```
exec ~/.local/bin/orcachi-run
```

- Usar `exec` y no `exec_always`. De todas formas, el lock evita duplicados al recargar Sway.
- El demonio hereda `SWAYSOCK` y `WAYLAND_DISPLAY` de Sway, así que no hay que importar ninguna variable.
- **Operación:**
  - logs: `tail -f ~/.local/state/orcachi/orcachi.log`;
  - reiniciar: `pkill -x orcachi` (el supervisor lo vuelve a levantar);
  - frenar todo: `pkill -f orcachi-run; pkill -x orcachi`.
- Opcional: una regla de `logrotate` de usuario o truncar el log al arrancar si crece mucho.

#### Opción B (si `openrc --version` ≥ 0.62): servicio de usuario OpenRC

Tiene la ventaja de `supervise-daemon` (respawn, `rc-service --user orcachi status`). Los servicios de usuario arrancan al hacer login (vía `pam_openrc`), **antes de que exista Sway**, así que conviene un runlevel `gui` que se active desde Sway y dejar pasar las variables de la sesión.

`~/.config/rc/init.d/orcachi` (repo: `openrc/orcachi`, `chmod +x`):

```sh
#!/sbin/openrc-run
description="Orcachi: puente Galaxy Watch -> Orca"
supervisor=supervise-daemon
command="${HOME}/.local/bin/orcachi"
respawn_delay=2
respawn_max=0
output_log="${XDG_STATE_HOME:-${HOME}/.local/state}/orcachi/orcachi.log"
error_log="${output_log}"

start_pre() {
  checkpath -d "$(dirname "${output_log}")"
}
```

`~/.config/rc/rc.conf`:

```
rc_env_allow="WAYLAND_DISPLAY SWAYSOCK XDG_RUNTIME_DIR"
```

Runlevel `gui`, apilado sobre `default`, que se activa desde Sway:

```sh
mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/rc/runlevels/gui"
rc-update --user --stack add default gui
rc-update --user add orcachi gui
```

En `~/.config/sway/config`: `exec openrc --user gui`.

Operación: `rc-service --user orcachi start|stop|restart|status`.

**Verificar** en tu versión: la ruta de los scripts (`~/.config/rc/init.d`; en las primeras versiones era `~/.config/openrc/init.d`), que `rc_env_allow` deje pasar `SWAYSOCK` y que el runlevel `gui` se active bien desde `exec`. Si alguna de estas cosas falla, usar la opción A.

### 6.8 Criterios de aceptación de la Fase 1

- Con un `curl` a `/toggle`, Orca empieza a dictar desde WatchMic en el último chat con foco; un segundo `toggle` termina.
- Con Orca cerrado → `orca_closed` y no se abre ningún micrófono.
- Estando en otra ventana, `toggle` trae Orca al frente y dicta donde estabas.
- `curl … /action -d '{"action":"tab.next"}'` cambia de pestaña.
- Con un token incorrecto → `401`.
- Tests unitarios de la máquina de estados, de cómo se arman los comandos (`subprocess` simulado) y del limitador de `/action`.

## 7. Fase 2: app del reloj con audio propio

### 7.1 Base técnica

- Kotlin, **Compose for Wear OS**, `minSdk 30`, paquete `com.orcachi.orquita`.
- Permisos: `INTERNET`, `RECORD_AUDIO`, `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_MICROPHONE`, `WAKE_LOCK`, `VIBRATE`.
- OkHttp para HTTP y WebSocket.
- Configuración (red y token):
  - `hosts`: lista ordenada de destinos. Se prueban en orden y se queda con el primero que responde a `/status`. Con Tailscale se usa la **IP `100.x`**, no el nombre MagicDNS (en modo userspace no se resuelve de forma confiable). Por ejemplo: `["100.x.y.z:8765", "192.168.1.20:8765"]`. En modo `lan` va solo la IP de `eth0`; en `both`, Tailscale primero.
  - `proxy`: `socks5://127.0.0.1:<puerto>` en modo Tailscale (TailSocks o Termux, §5.0). **Se aplica solo a los destinos `100.x`**; a la IP de la LAN se va directo. OkHttp lo usa para HTTP y WebSocket (un `ProxySelector` por destino).
  - `token`.
  - Se pasa en `local.properties` → `BuildConfig` al compilar, y se puede cambiar con `adb shell am broadcast -a com.orcachi.CONFIG --es hosts "h1,h2" --es proxy "…" --es token "…"` (un receiver que la guarda en DataStore).
  - Si se cae la conexión, reconecta volviendo a recorrer `hosts` desde el principio. Así, si Tailscale vuelve, se lo prefiere otra vez.
- Instalación: `./gradlew installDebug` por ADB inalámbrico.

### 7.2 Audio por WebSocket (`/audio?token=…`)

1. El reloj abre el WS y manda `{"type":"hello","format":"s16le","rate":16000,"channels":1}`.
2. Después manda frames **binarios** de PCM s16le mono a 16 kHz, de ~20 ms cada uno (640 bytes).
3. El demonio, al recibir `hello`, lanza `pw-cat --playback --target watch_sink --format s16 --rate 16000 --channels 1 -` y le escribe los frames en stdin. Con el **primer frame**, ejecuta `start` (§6.3, pasos 1, 3, 4 y 5) y le responde al reloj `{"type":"state","state":"recording"}`.
4. Al volver a tocar, el reloj manda `{"type":"stop"}` y **sigue mandando ~500 ms de audio** para no cortar el final. El demonio ejecuta `stop` (§6.4), manda `{"type":"state","state":"idle"}`, y recién ahí el reloj libera el micrófono.
5. Si se corta la conexión mientras graba, el demonio ejecuta `stop` por su cuenta.

En el reloj: un `ForegroundService` de tipo micrófono con `AudioRecord` (`VOICE_RECOGNITION`, 16 kHz, mono, PCM 16 bit). Arranca solo cuando tocás para dictar. El servicio también calcula el **nivel RMS** del audio para animar a Orquita (§8.3).

**Implementado (2026-12-11), con estas diferencias respecto del diseño de arriba:**

- **El token va en el header `Authorization: Bearer`, no en la URL.** OkHttp lo permite en el WebSocket y así no queda en logs ni en el proxy.
- **Una sesión de WebSocket = un dictado.** Al terminar, el demonio manda `state idle` y cierra; la app abre otra la próxima vez. La app empieza a grabar al tocar y guarda hasta 5 s de audio mientras conecta (pre-roll), así no se pierden las primeras palabras.
- **`stop` se manda después de la cola de 500 ms**, no antes. Si no, el demonio cortaría el dictado mientras todavía llega audio.
- **El demonio espera a que termine de sonar el audio ya enviado antes de cortar** (`WatchStream.flush`). `pw-cat` reproduce en tiempo real: el pre-roll llega de golpe y genera un atraso que, sin esto, hace que Orca pierda el final de la frase.
- **Fuente de audio `mic`**, no `VOICE_RECOGNITION` (§5.5). Se cambia con `ORCACHI_WATCH_AUDIO_SOURCE`.
- **Backend por env:** `ORCACHI_AUDIO_BACKEND=websocket` en el demonio. Con ese backend `/start` y `/toggle` por HTTP no sirven (el audio entra por `/audio`); `/stop`, `/status` y `/action` siguen andando.
- **Sesión bloqueada:** si corre `rustlock` (o los procesos de `ORCACHI_LOCK_PROCESSES`), el demonio responde `screen_locked` y no manda atajos: irían al bloqueador y no a Orca. `/status` informa `screen_locked`. *Sin verificar con la pantalla bloqueada de verdad.*
- **La app se compila en Podman** (`wear-app/build.sh`, imagen `react-native-android`, volúmenes `orcachi_*` copiados de los de `rolboard`) y se instala con `wear-app/install.sh`. AGP 9.4.1 con Kotlin incorporado, `compileSdk 37.2`, `targetSdk 36`. Configuración por `ORCACHI_WATCH_*` en `.env`; se puede cambiar sin recompilar con `adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es hosts ...`.
- **El primer pedido tras un rato inactivo es lento** (arranque en frío de `tailscaled` en el reloj, más de 1 s). La app precalienta la ruta al abrirse; el toque en frío tarda ~1,6 s hasta `recording`.

### 7.3 Criterios de aceptación de la Fase 2

- Sin ADB conectado: tocás → Orca dicta → tocás → el texto queda en el chat.
- No se pierden las primeras palabras (el atajo se manda recién cuando ya llega audio) ni se cortan las últimas.
- En reposo, el micrófono del reloj está apagado.
- Si la notebook no responde, el reloj lo muestra en menos de 3 s.

**Verificado (2026-12-11):** tocar → dictar → tocar con el reloj real, sin adb de por medio, transcribe en Orca. Tiempos medidos: `recording` a los ~1,6 s del toque (conexión en frío incluida), cierre a los ~1,6 s del segundo toque. Sesión de ~8 s sin advertencias en el demonio ni errores en la app.

- Pendiente de verificar: que el texto caiga en un campo enfocado (las pruebas se hicieron con Orca en Settings), el criterio de "no se pierden las primeras palabras" con una frase hablada justo al tocar, el aviso en < 3 s con la notebook apagada, y el comportamiento con la pantalla bloqueada de verdad.

## 8. Fase 3: Orquita, la cara de los agentes

Referencia visual: [`docs/orquita-estados.svg`](docs/orquita-estados.svg).

### 8.1 Estado agregado de los agentes (demonio, `agents.py`)

Cada `agents_poll_seconds`, el demonio ejecuta `orca agent list --json` (si Orca está abierto) y calcula un **mood** con esta prioridad:

| Prioridad | Condición                                                          | Mood                                      |
| --------- | ------------------------------------------------------------------ | ----------------------------------------- |
| 1         | Error de conexión o del demonio                                    | `error`                                   |
| 2         | Orca cerrado                                                       | `sleeping`                                |
| 3         | Dictado en `recording`                                             | `listening`                               |
| 4         | Dictado en `stopping` (Orca transcribiendo)                        | `thinking`                                |
| 5         | Algún agente en `blocked` o `waiting`                              | `waiting`                                 |
| 6         | Algún agente pasó de `working` a `done` desde la consulta anterior | `celebrating` (~1,5 s, después recalcula) |
| 7         | Algún agente en `working`                                          | `working`                                 |
| 8         | Si no se cumple nada de lo anterior                                | `idle`                                    |

### 8.2 Canal `/events` (WS persistente, demonio → reloj)

```json
{
  "type": "mood",
  "mood": "waiting",
  "count": { "working": 2, "waiting": 1 },
  "focus_agent": {
    "title": "Fix login",
    "workspace": "api",
    "agent": "claude",
    "state": "waiting"
  }
}
```

- `focus_agent`: el agente que explica el mood (el que espera; si no hay ninguno, el último que estuvo trabajando).
- Mandar solo cuando el mood cambia, más un latido cada 15 s.
- El reloj reconecta con espera exponencial y, mientras está desconectado, muestra el mood `error`.

### 8.3 Animación (Compose `Canvas`, sin assets)

| Mood          | Orquita                                                  | Extra                                                                                |
| ------------- | -------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| `sleeping`    | ojos cerrados (arcos), "z z" flotando                    | pantalla al mínimo de brillo                                                         |
| `idle`        | ojos normales; parpadea cada 3–6 s y mira a los costados |                                                                                      |
| `working`     | mira hacia abajo, a un tecladito que "tipea"             |                                                                                      |
| `waiting`     | ojos ámbar mirando al frente, "?"                        | **vibración doble** al entrar al estado; muestra `focus_agent.title` abajo, en chico |
| `listening`   | ojos grandes, ondas a los costados                       | **las ondas siguen el RMS real del micrófono**; borde rojo                           |
| `thinking`    | mira hacia arriba, tres puntos que laten                 |                                                                                      |
| `celebrating` | salta o sonríe (~1,5 s)                                  | vibración corta                                                                      |
| `error`       | ojos en "x" o un "!" rojo                                | vibración larga                                                                      |

Reglas:

- **Pantalla AMOLED:** el personaje se mueve unos píxeles cada tanto (deriva lenta) y el fondo es negro puro, para que no se queme. Brillo bajo en `sleeping` e `idle`.
- **Tocar** en cualquier parte de la cara = dictar (§7.2). Un toque largo = modo hold (si está habilitado).
- Pantalla siempre encendida mientras la app está abierta y el reloj cargando (`FLAG_KEEP_SCREEN_ON`). Si no está cargando, usar el modo ambiente.
- Paleta (la misma del SVG, **actualizada el 2026-12-11** para que ningún estado comparta color con otro): cian `#7fd8e8` en reposo, índigo `#7c8ad8` dormido, menta `#6ee7a8` trabajando, ámbar `#f5c26b` esperando, rojo `#e8606a` escuchando, violeta `#b9a6f5` pensando, rosa `#f472b6` festejando y rojo anaranjado `#ff6b57` en error. El aro toma un tinte del color del estado (gris en reposo). Las travesuras del reposo llevan accesorios propios: lentes dorados `#ffd166`, libro cálido, celular menta y notas rosas.

**Implementado (2026-12-11), primer tramo de la Fase 3:**

- `OrquitaFace.kt` dibuja los 8 estados con `Canvas`, con la geometría y la paleta de `estados.svg` (el SVG es la referencia de diseño; no se importa en ejecución). Se comparó cada cara contra el render del SVG: coinciden. `idle`, `celebrating` y `error` no estaban en el SVG y se dibujaron en el mismo estilo.
- Animaciones: `sleeping` ("z" que suben y se desvanecen), `idle` (parpadeo cada ~4,6 s y mirada a los costados), `working` (las teclas se encienden en secuencia), `waiting` ("?" que flota), `listening` (las ondas siguen el RMS real del micrófono), `thinking` (tres puntos que laten), `celebrating` (saltito) y `error` (las X tiemblan). Deriva de ±3 px sobre fondo negro (AMOLED), a ~30 fps.
- **El demonio calcula `mood` en `/status`** (`compute_mood`): `sleeping` si Orca está cerrado o la sesión bloqueada, `listening` si graba, `thinking` si está cortando, `idle` en el resto. La app lo consulta cada 3 s mientras está visible; sin respuesta muestra la cara de `error` con "Sin conexión". Durante un dictado manda el estado local del reloj.
- **Travesuras en `idle`** (`Behavior.kt`, `IdleDirector`): mientras está lista para dictar y el demonio está bien, cada 8 a 15 s (la primera a los 4 a 8 s) elige al azar una de seis y no repite la anterior: ponerse lentes, leer (con página que se da vuelta), mirar el celular (scroll), mirar a todos lados (con sorpresa), bostezar y seguir un ritmo con notas. Dura 3 a 6 s y un toque la corta. Se fuerzan para revisar con `--es behavior glasses|reading|phone|looking|yawn|beat` (`none` la quita). Verificado con capturas de cada una y del planificador eligiendo solas; **no medido:** el gasto de batería de dibujar la cara a ~30 fps de forma continua.
- **Estado de agentes y chat en la cara (2026-12-11):** `agents.py` consulta `orca-ide agent list --json` (y los `--environment` configurados) **a demanda**, cuando el reloj pide `/status`, con una caché de 8 s: cada consulta cuesta ~0,44 s de reloj y ~0,56 s de CPU porque la CLI lanza un Node. Calcula el `mood` (waiting > celebrating > working) y elige el chat en foco (necesita atención, luego trabajando, luego el último terminado en los últimos 30 min). `/status` agrega `focus` y `agents`; el mensaje del agente no se expone. La cara muestra proyecto y título arriba. Verificado con `tools/fake_orca_cli.py`; un entorno remoto caído (la VM) se ignora. **Sin verificar:** estados reales con Claude Code o Codex, y la doble vibración al entrar en `waiting`. **OpenCode:** Orca instala en `~/.config/opencode/plugins/` el plugin `orca-opencode-status.js`, que informa `SessionBusy`, `SessionIdle` y los pedidos de atención (`PermissionRequest`, `AskUserQuestion`) al endpoint de hooks de Orca; esos tres casos se corresponden con `working`, `done` y `waiting`, pero la correspondencia exacta no se vio en una ejecución real. `tools/watch_agents.py` sirve para verlo.
- **Cancelar con el botón de atrás (2026-12-11):** Orca cancela un dictado con un `Escape` suelto (`use-dictation-controls.ts`) y no tiene comando de CLI ni otro atajo para eso. El demonio lo manda (atajo `cancel`) solo si ve una captura de Orca activa, porque fuera de un dictado el Escape interrumpe al agente de la terminal; por eso no es una acción de `/action`. WebSocket `{"type":"cancel"}` y `POST /cancel`. Verificado con Orca real: la captura se suelta en ~0,95 s, no se escribe texto.
- **Elegir el chat desde el reloj (2026-12-11):** el `paneKey` de cada agente coincide con `tabId:leafId` de `orca-ide terminal list --json`, y de ahí sale el `handle` para `orca-ide terminal switch --terminal <handle>`. `POST /focus {"session": id}` hace esa unión, fija la elección (vale 5 min) y cambia la pestaña; `/status` agrega `sessions` en un orden estable (proyecto, worktree, id). En la app: un punto por sesión en el aro desde las 12 en sentido horario (color por estado, el elegido con borde), y la elección se mueve con el bisel (un detent, un paso, sin importar la magnitud; sentido horario = siguiente), con un arrastre circular por el aro (360/n grados por paso, entre 30 y 60) o con dos dedos (izquierda = siguiente). La elección da la vuelta al aro. A Orca se le pide el cambio recién a los 700 ms sin movimiento. **Verificado:** con Orca real, cambiar a otra sesión y volver mueve la pestaña visible; con la CLI simulada, el bisel por `adb shell input scroll`, el arrastre circular y que ráfagas de giros produzcan un solo pedido. **Verificado por el autor en el reloj real:** el giro del bisel y el deslizamiento con dos dedos (adb solo puede simular el bisel y un dedo). **Sin verificar:** agentes de tipo `chat`. **Límite:** un arrastre que empieza en el borde superior lo toma el sistema (panel de ajustes) y cancela el toque; Orca no informa cuál es la pestaña visible, así que la elección del reloj no sigue clics hechos en la notebook.
- Pendiente de la Fase 3: `working`, `waiting` y `celebrating` salen de `orca agent list` (§8.1, `agents.py`) y del canal `/events`; hoy solo se pueden ver forzándolos en un build de debug: `adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood waiting` (`--es mood none` lo quita). La vibración doble de `waiting`, el brillo bajo en `sleeping` y el modo ambiente tampoco están hechos.
- **Límite conocido:** el pre-roll que la app guarda mientras conecta llega de golpe y `pw-cat` lo reproduce en tiempo real, así que queda como atraso fijo durante la sesión (medido: 0,2–0,4 s con la ruta caliente, 2,7 s en una conexión en frío). Orca no pierde audio, pero el corte tarda ese tiempo de más.

### 8.4 Criterios de aceptación de la Fase 3

- Con Orca cerrado, Orquita duerme. Al abrir Orca, se despierta en menos de 5 s.
- Al lanzar un agente, pasa a `working`. Cuando el agente pide aprobación o input, pasa a `waiting`, vibra y muestra el título del agente.
- Al tocarla, pasa a `listening` y las ondas reaccionan a la voz.
- Después de 8 horas encendida no queda ninguna marca en la pantalla (prueba visual con fondo gris al final).

## 9. Fase 4: navegación con gestos

Todas las acciones van a `POST /action`, o por `/events` como `{"type":"action","action":"tab.next"}`. Orquita **mira hacia el lado** del cambio, así tenés una confirmación visual.

### 9.1 Bisel táctil (principal, el más confiable)

El Watch 5 tiene un bisel táctil: deslizar el dedo por el borde genera eventos rotativos (`onRotaryScrollEvent` / `RotaryInputModifier`).

- Sentido horario → `tab.next`; antihorario → `tab.prev`.
- Acumular el desplazamiento y disparar cada N unidades (configurable), para que una vuelta corta sea una sola pestaña.

### 9.2 Deslizamientos en pantalla

- Arriba o abajo → `worktree.up` / `worktree.down`.
- **No usar deslizamientos horizontales**, porque en Wear OS deslizar a la derecha cierra la app. Si se quieren usar, hay que desactivar ese comportamiento en la actividad y probar que no rompa la navegación del sistema.

### 9.3 Mover el reloj (descartado el 2026-12-11, ver §10)

Usa el **giroscopio** (`TYPE_GYROSCOPE`) y el **acelerómetro**. Pensado para cuando lo agarrás con la mano o lo tenés en un soporte que se puede inclinar:

- **Giro rápido** (_flick_) alrededor del eje Y, hacia la derecha o la izquierda → `tab.next` / `tab.prev`. Se dispara cuando la velocidad angular supera un umbral (por ejemplo, > 4 rad/s) y vuelve al reposo en menos de 400 ms.
- **Inclinación sostenida** (más de ~25° durante 600 ms) → repetir la acción cada 700 ms mientras dure. Sirve para recorrer muchas pestañas.
- **Doble golpecito** en la mesa o el reloj (pico del acelerómetro) → `tab.recent`.
- Contra falsos positivos:
  - pausa de 500 ms después de cada gesto;
  - ignorar gestos mientras está en `listening`;
  - procesar sensores solo con la app en primer plano (`SENSOR_DELAY_GAME`).
- Todos los umbrales se ajustan desde la configuración, y hay un modo de calibración que registra los picos en el log.

### 9.4 Criterios de aceptación de la Fase 4

- Una vuelta corta del bisel cambia exactamente una pestaña.
- Deslizar arriba o abajo cambia de workspace y no cierra la app.

## 10. Fuera de alcance y a futuro

- **Gestos por movimiento (§9.3):** descartados el 2026-12-11. El bisel y los deslizamientos cubren la navegación.
- **Cliente oficial de Tailscale y Tailware:** descartados (§5.0.1).
- **A futuro: tsnet dentro de la app.** Si TailSocks y Termux no quedan estables, la alternativa más limpia es incluir Tailscale en la propia app de Orquita con `tsnet`/`libtailscale` (código Go compilado para Android, en modo userspace, sin `VpnService`). La app sería su propio nodo de la tailnet, sin depender de terceros ni de Termux. Cuesta más armarlo (Go + gomobile/JNI), así que se evalúa después de la Fase 2.
- Usar la API RPC móvil de Orca (§2.4).
- Root, custom ROM o AsteroidOS en el reloj.
- Cualquier cosa del homelab.

## 11. Riesgos y validaciones (en este orden)

1. **Calidad del micrófono a distancia de escritorio** (§5.5). Si no sirve, el proyecto se frena acá.
2. **Que el foco vuelva al último chat** al traer Orca al frente. Si falla, buscar en Settings → Shortcuts una acción para enfocar el chat o composer y encadenarla antes del atajo de dictado.
3. **`wtype` y los atajos de Orca:** `wtype` sube un keymap virtual. Orca compara por `key` con respaldo por `code`, así que las letras deberían andar, pero los signos con Shift (`]`, `[`) pueden llegar como `}` / `{`. Si un atajo no responde, cambiarlo en Orca por letras o teclas F y actualizar `[shortcuts]`.
4. **El atajo dentro de un panel de terminal:** confirmar que Orca lo intercepte antes que la terminal.
5. **Que Electron liste WatchMic** (§5.1).
6. **`app_id` o `class` en Sway** (§5.3).
7. **El formato JSON de `orca agent list`** (§2.3) y su costo cada 2 s. Si pesa, subir el intervalo o filtrar con `--state`.
8. **Wear OS cerrando procesos en segundo plano:** el servicio de micrófono solo vive mientras graba. La app con la cara corre en primer plano. Si hace falta: `adb shell dumpsys deviceidle whitelist +com.orcachi.orquita`.
9. **Seguridad:** el demonio usa un token largo, escucha solo en la IP de la interfaz elegida (`tailscale0` o `eth0`, nunca `0.0.0.0`), filtra por `allow_from`, acepta solo las acciones de la lista y nunca ejecuta comandos arbitrarios. Con Tailscale, sumar una regla ACL que permita solo `tag:orcachi-watch → notebook:8765`.
10. **Red del reloj:** que Wear OS no cambie a Bluetooth vía el celular (§5.0, paso 2), y en LAN, el aislamiento de clientes del router.

## 12. Referencias

- Tailscale: <https://tailscale.com/kb> · modo userspace: <https://tailscale.com/kb/1112/userspace-networking> · binarios: <https://pkgs.tailscale.com/stable/>
- TailSocks: <https://github.com/bropines/tailsocks> · <https://f-droid.org/packages/io.github.bropines.tailscaled/>
- El cliente oficial falla en el Galaxy Watch 5: <https://github.com/topc-social/topc-tasks/issues/329> · <https://github.com/tailscale/tailscale/issues/12177>
- Orca: <https://github.com/stablyai/orca> · Docs: <https://orca.dev/docs> (settings, cli/overview, mobile)
- scrcpy audio: <https://github.com/Genymobile/scrcpy/blob/master/doc/audio.md>
- wtype: <https://github.com/atx/wtype>
- Compose for Wear OS: <https://developer.android.com/training/wearables/compose>
- Entrada rotativa en Wear OS: <https://developer.android.com/training/wearables/user-input/rotary-input>

## Notas de implementación: canal /events y mood por chat (2026-12-11)

- `GET /events` es un WebSocket que manda el cuerpo de `/status` al conectar y solo cuando cambia (el demonio compara cada segundo; la consulta a Orca sigue limitada por `ORCACHI_AGENTS_POLL_SECONDS`, ahora 4 s). La app elige el host con una consulta a `/status`, escucha `/events` y reconecta si se cae.
- El mood de los agentes sale del chat en foco (el elegido desde el reloj, o el que elige `pick_focus`), no del conjunto: un chat terminado no se ve "trabajando" porque otro trabaje. La celebración se registra por chat.
- La vibración de aviso la decide la app: se dispara cuando entra un agente nuevo en `waiting` o `blocked`, esté o no en foco. Usa pulsos de 350 ms a máxima amplitud con uso `ALARM`.
- Orca no expone cuál es la pestaña activa en su interfaz (`terminal list` no trae ese dato), así que "chat enfocado" significa el elegido desde el reloj.
- **Orden de los chats (2026-12-11):** el demonio ordena `sessions` del más reciente al más viejo (`updatedAt`). La app congela ese orden mientras el usuario navega (8 s sin tocar), para que la lista no se mueva bajo el dedo.
- **Cambio de chat:** `terminal switch` de Orca tarda unos 2,5 s por sí solo (medido); el demonio reutiliza la lista de terminales 60 s y reintenta con una lista fresca si el handle quedó viejo. La app espera 0,5 s sin movimiento antes de pedirlo.
- **Bisel fuera (2026-12-11):** la app ya no lee el bisel (`onRotaryScrollEvent`); el cambio de chat queda con el arrastre por el aro y los dos dedos. El bisel táctil del reloj del autor se estaba dañando con el uso.
