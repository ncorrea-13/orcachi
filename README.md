<div align="center">

<img src="docs/icon.svg" width="128" alt="Orcachi icon: Orquita's face" />

**A smartwatch on your desk as a microphone and dictation button for Orca**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![aiohttp](https://img.shields.io/badge/aiohttp-3-2C5BB4?logo=aiohttp&logoColor=white)](https://docs.aiohttp.org)
[![Kotlin](https://img.shields.io/badge/Kotlin-2.5-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org)
[![Jetpack Compose](https://img.shields.io/badge/Jetpack_Compose-1.13-4285F4?logo=jetpackcompose&logoColor=white)](https://developer.android.com/compose)
[![Wear OS](https://img.shields.io/badge/Wear_OS-6-4285F4?logo=wearos&logoColor=white)](https://wearos.google.com)
[![PipeWire](https://img.shields.io/badge/PipeWire-virtual_mic-2C2C2C)](https://pipewire.org)
[![Tailscale](https://img.shields.io/badge/Tailscale-optional-242424?logo=tailscale&logoColor=white)](https://tailscale.com)
[![Podman](https://img.shields.io/badge/Podman-build-892CA0?logo=podman&logoColor=white)](https://podman.io)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](#license)

[Español](README.es.md)

</div>

---

Orcachi turns a Galaxy Watch on your desk into a microphone and a dictation button for [Orca](https://github.com/stablyai/orca), the workspace for coding agents. You tap the watch, speak, and tap again. Orca's own dictation types what you said.

The watch app streams its microphone to a daemon on your notebook. The daemon plays that audio into a virtual PipeWire microphone that Orca uses as its input, and presses Orca's dictation shortcut when you start and stop. **Orquita**, the character on the watch face, shows the state. It sleeps while Orca is closed and opens its eyes wide while you speak.

Dictation works end to end on a Galaxy Watch5 Pro. The face follows your agents, and the watch doubles as a live microphone for the whole computer. The design notes and the measurements behind each decision live in [`docs/PLAN.md`](docs/PLAN.md), written in Spanish.

<p align="center"><img src="docs/estados.svg" width="680" alt="Orquita, the character on the watch: asleep, working, waiting, listening and thinking" /></p>

## Features

- **Dictation from the watch:** tap the face to start, tap again to stop. The app records while it connects and sends that audio first, so the opening words survive a slow connection.
- **Audio over your own network:** 16 kHz PCM through a WebSocket, over Tailscale or your LAN. The audio stays on your machines.
- **Orquita's face:** nine moods drawn with Compose `Canvas`: sleeping, idle, working, waiting, listening, thinking, celebrating, error and microphone. While you speak, the sound waves follow the real microphone level.
- **Idle gestures:** while it waits for you, Orquita puts on glasses, reads a book, scrolls a phone, looks around, yawns or follows a beat. A tap interrupts any of them.
- **Real state:** the daemon reports whether Orca is open, whether the session is locked and whether Orca is capturing audio. The face follows that report.
- **The chat on the face:** the daemon picks the agent chat that needs you (blocked or waiting), else one that is working, else the last one that finished. The face shows its project and title on top and takes its mood from that chat alone: if you pick a chat that already finished, Orquita does not work because another chat does. The watch buzzes hard twice when any agent starts waiting for you, focused or not.
- **Pick the chat from the watch:** one dot per agent session sits on the ring, colored by state, and the selected one shows its project and title. Drag a finger around the ring or swipe with two fingers to move the selection. The bezel does nothing on purpose. When you stop for 0.7 s, Orca switches to that chat.
- **Microphone mode:** press and hold the face for about half a second and the watch becomes a live microphone for the whole computer (`watch_mic` is the default source). The face turns cyan with a microphone and the sound waves follow your voice. A short tap turns it off. It never presses any Orca shortcut. Without a tap the microphone stays on, so look for the cyan face.
- **Cancel with Back:** the watch's back button discards a dictation in progress. Outside a dictation it leaves the app as usual.
- **Safe defaults:** the daemon checks a bearer token and the source address of each request, and binds only to the IPs of the interfaces you choose. It refuses `0.0.0.0`. It also refuses to press keys while the screen is locked, because the keys would reach the locker instead of Orca.
- **Configuration by environment:** settings are `ORCACHI_*` variables, and [`.env.example`](.env.example) lists them.
- **Containerized build:** Podman builds the watch app, so the host needs no Android SDK.
- **Fallback audio path:** scrcpy over adb carries the microphone when the app is not installed.

## Status

| Phase | Scope                                                       | State                                                                                              |
| ----- | ----------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| 0     | Network and notebook setup (Tailscale or LAN, virtual mic)  | Done                                                                                               |
| 1     | Daemon and audio over scrcpy                                | Done                                                                                               |
| 2     | Watch app with its own audio                                | Done, verified with the real watch                                                                 |
| 3     | Animated face and agent state                               | Done for OpenCode, checked against real runs (`working`, `waiting`, `done`). Claude Code and Codex runs are still unchecked |
| 4     | Navigation with gestures (ring drag, two-finger swipe)      | Done                                                                                               |

Known limits:

- Orca needs an open window and an unlocked session. Lock detection matches process names (`ORCACHI_LOCK_PROCESSES`). Tests cover it, but it has not run against a real locked session.
- The audio recorded while the app connects arrives in one burst and plays back in real time. Stopping takes that much longer: 0.2 to 0.4 s on a warm connection, up to 2.7 s on a cold one.
- The face redraws at about 30 fps while the app is open. The battery cost is not measured.
- Agent state comes from `orca agent list`. I checked `working`, `waiting` and `celebrating` against a simulated CLI (`tools/fake_orca_cli.py`). Orca reports OpenCode through a plugin it installs in OpenCode's config (`orca-opencode-status.js`), which sends busy, idle and permission or question requests. I read that plugin, but have not yet watched a live OpenCode, Claude Code or Codex run go through those states: `tools/watch_agents.py` does that.
- Switching only works for agents that run in a terminal tab, and the daemon does not read Orca's visible tab back: if you click another tab on the notebook, the dots on the watch do not follow. A selection made on the watch holds for 5 minutes, then the face goes back to the automatic pick.
- A circular drag cannot start at the very top of the ring: the system takes it for the pull-down panel. The two-finger swipe works on the author's watch. Automated checks cover only a single finger, because adb cannot inject two.
- Each query to Orca's CLI costs about 0.5 s of CPU. The daemon asks only while the watch app is open and reuses the answer for 4 s.
- Cancel sends a plain Escape. Orca treats it as "discard the dictation" only while it records, and in a terminal it would interrupt the agent. The daemon sends it only when it sees Orca capturing, and a dictation that ends in the same instant could still let one through.

## Stack

| Layer      | Tech                                             |
| ---------- | ------------------------------------------------ |
| Daemon     | Python 3.11+, aiohttp                            |
| Audio      | PipeWire virtual sink and microphone, `pw-cat`   |
| Keystrokes | Sway (`swaymsg`) and `wtype`                     |
| Watch app  | Kotlin, Jetpack Compose (`Canvas`), OkHttp       |
| Network    | Tailscale (userspace SOCKS5 on the watch) or LAN |
| Build      | Podman, Gradle with AGP 9                        |

More: [`docs/PLAN.md`](docs/PLAN.md).

## Requirements

- A notebook running Sway on Wayland, with PipeWire (`pipewire-pulse`), `wtype`, `swaymsg`, `pactl`, `pw-cat`, `pgrep` and Python 3.11+ with `aiohttp`.
- Orca running as a window (Wayland `app_id` `orca`).
- A Wear OS watch with Wi-Fi and wireless debugging. The app targets Wear OS 3 and later, and the author tests it on a Galaxy Watch5 Pro with Wear OS 6.
- Tailscale on the notebook, plus [TailSocks](https://f-droid.org/packages/io.github.bropines.tailscaled/) in proxy mode on the watch. The official Tailscale app crashes on Wear OS (see [`PLAN.md`](PLAN.md), section 5.0). A LAN works as well.
- Podman and `adb` on the notebook, to build and install the app.

## Quick start

### 1. Virtual microphone

```bash
mkdir -p ~/.config/pipewire/pipewire-pulse.conf.d
cp pipewire/50-watchmic.conf ~/.config/pipewire/pipewire-pulse.conf.d/
```

Restart `pipewire-pulse` (or log out and in), then check that `watch_mic` shows up:

```bash
pactl list short sources
```

In Orca, open **Settings, Voice**, pick **WatchMic** as the microphone and download a speech model.

### 2. Daemon

```bash
cp .env.example .env
daemon/run.sh --gen-token   # paste the output into ORCACHI_TOKEN
$EDITOR .env                # ORCACHI_ALLOW_FROM, ORCACHI_ADB_SERIAL, network
daemon/run.sh --check       # validates config and environment, does not listen
daemon/run.sh
```

`run.sh` loads `.env`, and any `ORCACHI_*` variable already exported in your shell takes priority. To start it with the session, add one line to your Sway config:

```
exec /path/to/orcachi/daemon/run.sh
```

### 3. Network

**Tailscale.** Run TailSocks on the watch in proxy mode and log it in with an auth key tagged `tag:orcachi-watch`. Then limit the watch to the daemon's port with an ACL grant (replace the IP with your notebook's):

```json
"tagOwners": { "tag:orcachi-watch": ["autogroup:admin"] },
"grants": [
  { "src": ["tag:orcachi-watch"], "dst": ["100.64.0.1"], "ip": ["tcp:8765"] }
]
```

Keep your other grants, and take the watch out of any `"src": ["*"]` rule. `tools/net-check.sh` tests the whole path: direct connection, proxy, latency and the ACL.

**LAN.** Set `ORCACHI_NETWORK_MODE=lan` and `ORCACHI_ALLOW_FROM` to the watch's address. On a LAN the token travels in clear text, so prefer Tailscale.

### 4. Watch app

Create the three cache volumes once. The first build downloads Gradle, the SDK platform and the dependencies, several GB in total:

```bash
for v in gradle-cache android-sdk android-keys; do podman volume create orcachi_$v; done
```

Then set `ORCACHI_TOKEN`, `ORCACHI_WATCH_HOSTS` and, with Tailscale, `ORCACHI_WATCH_PROXY` in `.env`, and build and install:

```bash
wear-app/build.sh      # APK in wear-app/dist/orquita-debug.apk
wear-app/install.sh    # installs over adb and grants microphone and notifications
```

The build bakes the token into the APK, so keep the APK private. Open the app and tap the face.

### Prebuilt APK

Pushing a tag such as `v0.2.0` runs the release workflow: it tests the daemon, builds the APK and attaches it to a GitHub release. That APK has no token or addresses inside. Install it and give it your settings over adb:

```bash
adb install -r orquita-0.2.0.apk
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115" --es token "<your token>"
```

GitHub signs it with its own debug key, so Android refuses to update an APK you built locally: run `adb uninstall com.orcachi.orquita` first. Then grant the permissions with `adb shell pm grant com.orcachi.orquita android.permission.RECORD_AUDIO` and the same for `android.permission.POST_NOTIFICATIONS`.

## Configuration

Set these in `.env`. The daemon reads them at start, and the app build reads the three `ORCACHI_WATCH_*` variables.

| Variable                                | Where  | Description                                                                                                 |
| --------------------------------------- | ------ | ----------------------------------------------------------------------------------------------------------- |
| `ORCACHI_TOKEN`                         | both   | Bearer token, at least 32 characters. Generate one with `daemon/run.sh --gen-token`                         |
| `ORCACHI_NETWORK_MODE`                  | daemon | `tailscale` (default), `lan` or `both`                                                                      |
| `ORCACHI_PORT`                          | daemon | Listen port. Default `8765`                                                                                 |
| `ORCACHI_TAILSCALE_IFACE`               | daemon | Interface whose IP the daemon binds in `tailscale` mode. Default `tailscale0`                               |
| `ORCACHI_LAN_IFACE`                     | daemon | Same, for `lan` mode. Default `eth0`                                                                        |
| `ORCACHI_BIND_HOSTS`                    | daemon | Fixed IPs to bind, comma separated. Overrides the interfaces. The daemon rejects `0.0.0.0`                  |
| `ORCACHI_ALLOW_FROM`                    | daemon | Allowed source networks. Defaults to `100.64.0.0/10` with Tailscale, and is required otherwise              |
| `ORCACHI_AUDIO_BACKEND`                 | daemon | `scrcpy` (code default) or `websocket`. `.env.example` sets `websocket`                                     |
| `ORCACHI_AUDIO_SINK`                    | daemon | Virtual sink name. Default `watch_sink`                                                                     |
| `ORCACHI_AUDIO_LATENCY_MS`              | daemon | Playback buffer toward `watch_mic`. Default `250`. The watch Wi-Fi delivers audio in bursts (stalls up to 190 ms measured), and a smaller buffer drops audio as crackle. Lower it only if the delay bothers you |
| `ORCACHI_AUDIO_SOURCE`                  | daemon | Virtual microphone name. Default `watch_mic`                                                                |
| `ORCACHI_ORCA_APP_ID`                   | daemon | Wayland `app_id` of Orca's window. Default `orca`                                                           |
| `ORCACHI_ORCA_PROCESS`                  | daemon | Process name used when Sway cannot be queried. Default `orca-ide`                                           |
| `ORCACHI_CAPTURE_MATCH`                 | daemon | Fragments of the binary or app name that mark Orca's capture stream. Default `orca`                         |
| `ORCACHI_LOCK_PROCESSES`                | daemon | Processes that mean the session is locked. Default `rustlock,swaylock,hyprlock,gtklock,waylock`             |
| `ORCACHI_ORCA_CLI`                      | daemon | Orca's CLI. Default `orca-ide`                                                                              |
| `ORCACHI_ORCA_ENVIRONMENTS`             | daemon | Remote Orca environments to query as well (`--environment` selectors, comma separated). One that does not answer is skipped |
| `ORCACHI_AGENTS_POLL_SECONDS`           | daemon | How long the daemon reuses an agent query. Default `4`, `0` turns the feature off                           |
| `ORCACHI_AGENTS_RECENT_MINUTES`         | daemon | How long a finished chat stays on the face. Default `30`                                                    |
| `ORCACHI_SHORTCUT_*`                    | daemon | Orca shortcuts as `mod+mod+key` (`DICTATION`, `CANCEL`, `TAB_NEXT`, `TAB_PREV`, `TAB_RECENT`, `WORKTREE_UP`, `WORKTREE_DOWN`) |
| `ORCACHI_ADB_SERIAL`                    | daemon | adb serial of the watch. Required for the `scrcpy` backend when adb sees more than one device               |
| `ORCACHI_SCRCPY_ARGS`                   | daemon | Arguments for the `scrcpy` backend                                                                          |
| `ORCACHI_KEEP_STREAM_OPEN`              | daemon | `1` keeps scrcpy running between dictations. Default `0`                                                    |
| `ORCACHI_WARMUP_MS`, `ORCACHI_SCRCPY_STARTUP_S` | daemon | Settling time after scrcpy starts, and how long to wait for its audio                               |
| `ORCACHI_LOG_LEVEL`                     | daemon | Python log level. Default `INFO`                                                                            |
| `ORCACHI_PYTHON`                        | daemon | Interpreter that `run.sh` uses. Default `/usr/bin/python3`, which needs `aiohttp`                           |
| `ORCACHI_WATCH_HOSTS`                   | app    | `IP:port` destinations, in order of preference. The app keeps the first that answers `/status`              |
| `ORCACHI_WATCH_PROXY`                   | app    | SOCKS5 proxy for `100.x` destinations, such as `socks5://127.0.0.1:48115`. Empty means no proxy            |
| `ORCACHI_WATCH_AUDIO_SOURCE`            | app    | `mic` (default), `voice_recognition` or `unprocessed`                                                       |

You can change the app's destinations without rebuilding:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
  --es hosts "100.64.0.1:8765" --es proxy "socks5://127.0.0.1:48115"
```

## API

Routes need `Authorization: Bearer <token>` and a source address in `ORCACHI_ALLOW_FROM`.

| Method | Route     | Effect                                                                                             |
| ------ | --------- | -------------------------------------------------------------------------------------------------- |
| `GET`  | `/status` | `dictation`, `orca_running`, `orca_capturing`, `screen_locked`, `mood`, `focus` (the chat to show), `sessions` (every agent session, most recent first) and `agents` (counts) |
| `POST` | `/action` | `{"action": "tab.next"}`. Only the configured navigation actions, at most one every 150 ms         |
| `POST` | `/stop`   | Ends a dictation                                                                                   |
| `POST` | `/cancel` | Discards a dictation. Sends no key unless Orca is capturing                                        |
| `POST` | `/focus`  | `{"session": "<id>"}`. Selects that chat and asks Orca to show its terminal tab, at most one every 300 ms |
| `POST` | `/start`, `/toggle` | Start or toggle dictation. Only with the `scrcpy` backend, where the audio does not come from the app |
| `GET`  | `/audio`  | WebSocket for the watch app (see below)                                                            |
| `GET`  | `/events` | WebSocket that pushes the `/status` body when it connects and every time it changes. The app falls back to reconnecting if it drops |

`/audio` carries one dictation per session. Adding `"mode":"mic"` to the hello makes it a live microphone session instead: no Orca shortcut, no wait for pending audio when it stops. The client sends `{"type":"hello","format":"s16le","rate":16000,"channels":1}`, then binary frames of 20 ms PCM, then `{"type":"stop"}` after it has sent the last audio, or `{"type":"cancel"}` to discard the dictation. The daemon answers `{"type":"state","state":"recording"}` once Orca captures, and `{"type":"state","state":"idle"}` when it finishes. Errors arrive as `{"type":"error","code":...}`.

Error codes: `orca_closed`, `screen_locked`, `audio_unavailable`, `focus_failed`, `no_capture`, `unknown_action`, `session_not_found`, `switch_failed`, `switch_unsupported`, `rate_limited`, `busy`, `unauthorized` and `forbidden`.

## Development

```bash
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v
```

`tools/fake_watch.py` plays a raw 16 kHz PCM file against `/audio`, as the app would. `tools/net-check.sh` checks the notebook and watch connection. `tools/watch_agents.py` prints each state change of Orca's agents as the daemon sees it, which shows what a real agent such as OpenCode reports. `tools/fake_orca_cli.py` stands in for Orca's CLI, so you can try the agent states without running an agent:

```bash
echo '[{"state":"waiting","repo":"proj","title":"Fix the login test"}]' > /tmp/agents.json
FAKE_AGENTS_FILE=/tmp/agents.json ORCACHI_ORCA_CLI=tools/fake_orca_cli.py daemon/run.sh
```

Debug builds of the app can force a face or a gesture, for screenshots:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood listening
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es behavior glasses
```

Moods: `sleeping`, `idle`, `working`, `waiting`, `listening`, `thinking`, `celebrating`, `error`. Gestures: `glasses`, `reading`, `phone`, `looking`, `yawn`, `beat`. Use `none` to clear either one.

## Project Structure

`daemon/` (Python), `wear-app/` (Gradle project) and `pipewire/` (virtual microphone). `tools/` holds the network check and the fake watch. [`estados.svg`](estados.svg) is the design reference for Orquita, and [`PLAN.md`](PLAN.md) holds the plan, the measurements and the decisions.

## About

Personal project, built to dictate to Orca from a watch on the desk.

## License

MIT - see [LICENSE](LICENSE) for details.

---

_Mendoza, Argentina · Nicolás Correa ([ncorrea-13](https://github.com/ncorrea-13))_
