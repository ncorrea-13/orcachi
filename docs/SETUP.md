# Setup

## 1. Virtual microphone

```bash
mkdir -p ~/.config/pipewire/pipewire-pulse.conf.d
cp pipewire/50-watchmic.conf ~/.config/pipewire/pipewire-pulse.conf.d/
```

Restart `pipewire-pulse` (or log out and in), then check that `watch_mic` shows up:

```bash
pactl list short sources
```

In Orca, open **Settings, Voice**, pick **WatchMic** as the microphone, and download a speech model.

## 2. Daemon

```bash
cp .env.example .env
daemon/run.sh --gen-token   # paste the output into ORCACHI_TOKEN
$EDITOR .env                # ORCACHI_ALLOW_FROM, ORCACHI_ADB_SERIAL, network
daemon/run.sh --check       # validates config and environment, does not listen
daemon/run.sh
```

`run.sh` loads `.env`. An `ORCACHI_*` variable already exported in your shell takes priority.

To start it with the session, add one line to your Sway config:

```conf
exec /path/to/orcachi/daemon/run.sh
```

The daemon uses the system Python (`/usr/bin/python3`) with `aiohttp`. There is no venv.

## 3. Network

### Tailscale

Run [TailSocks](https://f-droid.org/packages/io.github.bropines.tailscaled/) on the watch in proxy mode and log it in with an auth key tagged `tag:orcachi-watch`. Then limit the watch to the daemon's port with an ACL grant (replace the IP with your notebook's):

```json
"tagOwners": { "tag:orcachi-watch": ["autogroup:admin"] },
"grants": [
  { "src": ["tag:orcachi-watch"], "dst": ["100.64.0.1"], "ip": ["tcp:8765"] }
]
```

Keep your other grants, and take the watch out of any `"src": ["*"]` rule.

`tools/net-check.sh` tests the whole path: direct connection, proxy, latency, and the ACL.

### LAN

Set `ORCACHI_NETWORK_MODE=lan` and `ORCACHI_ALLOW_FROM` to the watch's address. On a LAN the token travels in clear text, so prefer Tailscale.

## 4. Watch app

Create the three cache volumes once. The first build downloads Gradle, the SDK platform, and the dependencies (several GB total):

```bash
for v in gradle-cache android-sdk android-keys; do podman volume create orcachi_$v; done
```

Set `ORCACHI_TOKEN`, `ORCACHI_WATCH_HOSTS`, and, with Tailscale, `ORCACHI_WATCH_PROXY` in `.env`, then build and install:

```bash
wear-app/build.sh      # APK in wear-app/dist/orquita-debug.apk
wear-app/install.sh    # installs over adb and grants microphone and notifications
```

The build bakes the token into the APK, so keep the APK private. Open the app and tap the face.

You can change the app's destinations without rebuilding:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115"
```

## Prebuilt APK

Pushing a tag such as `v0.2.0` runs the release workflow: it tests the daemon, builds the APK, and attaches it to a GitHub release. That APK has no token or addresses inside. Install it and give it your settings over adb:

```bash
adb install -r orquita-0.2.0.apk
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115" --es token "<your token>"
```

GitHub signs it with its own debug key, so Android refuses to update an APK you built locally. Run `adb uninstall com.orcachi.orquita` first.

Then grant the permissions:

```bash
adb shell pm grant com.orcachi.orquita android.permission.RECORD_AUDIO
adb shell pm grant com.orcachi.orquita android.permission.POST_NOTIFICATIONS
```
