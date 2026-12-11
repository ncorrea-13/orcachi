# AGENTS.md - orcachi

## Qué es

Un reloj (Galaxy Watch5 Pro) sobre el escritorio que sirve de micrófono y botón de dictado para Orca, con una cara animada (Orquita) que refleja el estado de los agentes. Dos piezas:

- `daemon/`: Python 3.11+ con aiohttp. Corre en la notebook, recibe el audio del reloj, lo reproduce en un micrófono virtual de PipeWire y habla con Orca.
- `wear-app/`: Kotlin y Jetpack Compose para Wear OS. Captura el micrófono, dibuja la cara y manda gestos.

Contexto, decisiones y mediciones: `docs/PLAN.md` (en español). Uso e instalación: `README.md` (con copia en español en `README.es.md`).

## Reglas de trabajo

1. **Probá en el reloj real antes de dar algo por hecho.** Las capturas (`adb exec-out screencap`), el log del demonio y `adb logcat` son la prueba. "Compila" y "pasan los tests" no alcanzan para la app.
2. **Un cambio, un commit.** Conventional Commits en inglés, en pasado y con scope (`feat(daemon): added ...`). Sin atribución de IA. Validá antes de commitear.
3. **Nada personal en el repo.** Las IPs, el serial de adb y el token viven solo en `.env` (fuera de git). Los ejemplos usan los placeholders de `.env.example` (`100.64.0.1`, `192.168.1.50`).
4. **Toda la configuración va por `ORCACHI_*`.** Una variable nueva se agrega en `config.py`, en `.env.example` y en la tabla de ambos READMEs.
5. **Los dos READMEs cambian juntos** (inglés y español), con el mismo contenido. Estilo: voz activa, sin adverbios, sin guiones largos.
6. **Si el código y `docs/PLAN.md` no coinciden, manda el código.** Corregí el plan o agregá una nota al final con fecha.
7. **Comentarios del código y mensajes de log en español**, como el resto del repo. La UI del reloj va en inglés.

## Cómo se corre

```bash
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v   # 67 tests, sin red ni Orca real
daemon/run.sh --check                                                  # muestra la config efectiva y qué falta
daemon/run.sh                                                          # corre el demonio
wear-app/build.sh && wear-app/install.sh                               # APK en Podman, instalación por adb
```

- El demonio usa el Python del sistema (`/usr/bin/python3`), que tiene aiohttp. No hay venv.
- Un solo demonio por sesión (candado en `/run/user/1000/orcachi.lock`). Arranca solo desde `~/.config/sway/startup`, con el log en `~/.cache/orcachi/daemon.log`.
- Para reiniciarlo: `kill` y esperar a que cierre antes de lanzar otro. A veces un `SIGTERM` tarda más de 12 s y hay que usar `kill -9`.
- La build usa Podman: necesita `nft` en el PATH (`export PATH=$PATH:/usr/sbin:/sbin`). Tarda entre 2 y 3,5 minutos.

## Herramientas de prueba (`tools/`)

- `fake_orca_cli.py`: simula la CLI de Orca. Se usa con `ORCACHI_ORCA_CLI` y `FAKE_AGENTS_FILE` (lista de agentes en JSON, se relee en cada consulta).
- `fake_watch.py`: reloj simulado que manda audio PCM a `/audio`.
- `watch_agents.py`: graba las transiciones de estado de los agentes tal como las ve el demonio. `ORCACHI_ORCA_ENVIRONMENTS=vm` suma los entornos.
- `net-check.sh`: verifica la ruta de red del reloj.

Pruebas por adb en el reloj:

```bash
adb -s $ORCACHI_ADB_SERIAL shell input motionevent DOWN 225 225; sleep 1.2; adb ... motionevent UP 225 225   # pulsación larga: modo micrófono
adb ... shell input tap 225 225                                                                                # toque: dictado, o apaga el micrófono
adb ... shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood waiting      # fuerza una cara (solo build debug)
```

`input swipe` con la misma coordenada simula una pulsación, pero el primer gesto tras despertar el reloj a veces se pierde: verificá con una captura.

## Arquitectura en una pasada

- **Audio:** el reloj manda PCM s16le a 16 kHz por WebSocket (`/audio`). El demonio lo reproduce con `pw-cat` en `watch_sink`, y Orca lee `watch_mic`. El colchón de `pw-cat` (`ORCACHI_AUDIO_LATENCY_MS`, 250) absorbe las ráfagas del Wi-Fi del reloj. Con menos suena a estática.
- **Dos modos en `/audio`:** dictado (dispara el atajo de Orca al empezar y al parar) y micrófono (`"mode":"mic"` en el hello: solo transmite, no toca Orca).
- **Estado:** el reloj abre `/events` (WebSocket) y recibe el cuerpo de `/status` al conectar y cuando cambia. Si el canal cae, reconecta.
- **Agentes:** `agents.py` consulta `orca-ide agent list --json` por entorno (`local` y los de `ORCACHI_ORCA_ENVIRONMENTS`). Cada entorno se refresca de fondo por separado, y `/status` espera como máximo 1,5 s. Una VM lenta no debe frenar la respuesta.
- **Mood por chat:** la cara toma su estado del chat en foco (el elegido en el reloj, o el que decide `pick_focus`), no del conjunto.
- **Cambio de chat:** `POST /focus` hace `terminal switch` en Orca (unos 2,5 s propios de Orca). Solo anda para agentes que corren en una terminal.
- **Red:** el reloj llega por Tailscale con TailSocks (SOCKS5 en `127.0.0.1:48115` del reloj) o por LAN. El demonio escucha solo en las IPs de las interfaces elegidas, con token y lista de orígenes.

## Gotchas

- **No hay `grep`:** usá `rg`.
- **`terminal list` y `terminal switch` de la CLI de Orca son lentos** (0,7 a 2,5 s). El demonio reutiliza la lista de terminales 60 s.
- **Orca no informa qué pestaña está activa.** "Chat enfocado" significa el elegido desde el reloj.
- **El reloj no usa el bisel** a propósito (se está dañando). Los gestos son el arrastre por el aro y los dos dedos.
- **El reloj está limpiado:** hay 53 paquetes deshabilitados con `pm disable-user`. El estado previo y los scripts de reversa están en `~/Projects/things/dotfiles/local/android-debloat/watch5pro-orcachi/` (fuera de este repo). No deshabilites Play Services, `wearable.app`, sysui, red ni TailSocks.
- **zsh:** `$var:name` es un modificador, usá `${var}:name`. Una variable con espacios (`A="adb -s X"`) no se expande como comando: usá una función.
- **`pkill -f` puede matar tu propio comando.** Buscá el PID con `ps -eo pid,args | awk` y matalo por número.
- **Pruebas de audio:** `pw-record` contra `watch_mic` no se puede medir sin voz real; un tono por los parlantes no llega al reloj.
- **El 6768 de Orca** (`orca-ide`) escucha en `0.0.0.0`. El `ufw` de la notebook deja entrar solo `tailscale0` y `docker0`.

## Qué no hacer

- No pongas el demonio en `0.0.0.0` ni aceptes acciones fuera de la lista (`/action` solo atiende las configuradas).
- No mandes `Escape` a Orca fuera de un dictado: en una terminal interrumpe al agente.
- No agregues polling en el reloj: el estado llega por `/events`.
- No toques `.env` ni lo muestres. Tiene el token.
- No pushees ni publiques sin que el usuario lo pida. El repo no tiene remoto.

## Pendiente

- Probar Claude Code y Codex reales (solo se verificó OpenCode).
- Evento de permiso de OpenCode (`PermissionRequest`): se probó la pregunta, no el permiso.
- Arranque con Sway sin probar con un reinicio de sesión real.
- Comprobar con voz real que las interferencias del micrófono ya no se oyen.
- Publicar el repo.
