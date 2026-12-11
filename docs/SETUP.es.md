# Instalación

## 1. Micrófono virtual

```bash
mkdir -p ~/.config/pipewire/pipewire-pulse.conf.d
cp pipewire/50-watchmic.conf ~/.config/pipewire/pipewire-pulse.conf.d/
```

Reiniciá `pipewire-pulse` (o cerrá sesión y volvé a entrar) y comprobá que aparece `watch_mic`:

```bash
pactl list short sources
```

En Orca, abrí **Settings, Voice**, elegí **WatchMic** como micrófono y bajá un modelo de voz.

## 2. Demonio

```bash
cp .env.example .env
daemon/run.sh --gen-token   # pegar el resultado en ORCACHI_TOKEN
$EDITOR .env                # ORCACHI_ALLOW_FROM, ORCACHI_ADB_SERIAL, red
daemon/run.sh --check       # valida la config y el entorno, sin escuchar
daemon/run.sh
```

`run.sh` carga `.env`. Una variable `ORCACHI_*` ya exportada en tu shell tiene prioridad.

Para arrancarlo con la sesión, agregá una línea a la config de Sway:

```conf
exec /ruta/a/orcachi/daemon/run.sh
```

El demonio usa el Python del sistema (`/usr/bin/python3`) con `aiohttp`. No hay venv.

## 3. Red

### Tailscale

Corré [TailSocks](https://f-droid.org/packages/io.github.bropines.tailscaled/) en el reloj en modo proxy e iniciá sesión con una auth key con el tag `tag:orcachi-watch`. Después limitá el reloj al puerto del demonio con un grant de ACL (cambiá la IP por la de tu notebook):

```json
"tagOwners": { "tag:orcachi-watch": ["autogroup:admin"] },
"grants": [
  { "src": ["tag:orcachi-watch"], "dst": ["100.64.0.1"], "ip": ["tcp:8765"] }
]
```

Conservá tus otros grants y sacá al reloj de cualquier regla con `"src": ["*"]`.

`tools/net-check.sh` prueba todo el camino: conexión directa, proxy, latencia y la ACL.

### LAN

Definí `ORCACHI_NETWORK_MODE=lan` y `ORCACHI_ALLOW_FROM` con la dirección del reloj. En una LAN el token viaja en texto plano, así que conviene Tailscale.

## 4. App del reloj

Creá una vez los tres volúmenes de caché. El primer build baja Gradle, la plataforma del SDK y las dependencias (varios GB en total):

```bash
for v in gradle-cache android-sdk android-keys; do podman volume create orcachi_$v; done
```

Definí `ORCACHI_TOKEN`, `ORCACHI_WATCH_HOSTS` y, con Tailscale, `ORCACHI_WATCH_PROXY` en `.env`, y después compilá e instalá:

```bash
wear-app/build.sh      # APK en wear-app/dist/orquita-debug.apk
wear-app/install.sh    # instala por adb y concede micrófono y notificaciones
```

El build incrusta el token en el APK, así que mantené el APK en privado. Abrí la app y tocá la cara.

Podés cambiar los destinos de la app sin recompilar:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115"
```

## APK ya compilado

Al pushear un tag como `v0.2.0` corre el workflow de release: prueba el demonio, compila el APK y lo adjunta a un release de GitHub. Ese APK no lleva token ni direcciones. Instalalo y pasale tu configuración por adb:

```bash
adb install -r orquita-0.2.0.apk
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115" --es token "<tu token>"
```

GitHub lo firma con su propia clave de debug, así que Android no deja actualizar un APK que compilaste en tu máquina. Corré `adb uninstall com.orcachi.orquita` antes.

Después concedé los permisos:

```bash
adb shell pm grant com.orcachi.orquita android.permission.RECORD_AUDIO
adb shell pm grant com.orcachi.orquita android.permission.POST_NOTIFICATIONS
```
