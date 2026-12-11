# Reference

## Configuration

Set these in `.env`. The daemon reads them at start. The app build reads the `ORCACHI_WATCH_*` variables.

| Variable | Where | Description |
| --- | --- | --- |
| `ORCACHI_TOKEN` | both | Bearer token, at least 32 characters. Generate one with `daemon/run.sh --gen-token`. |
| `ORCACHI_NETWORK_MODE` | daemon | `tailscale` (default), `lan`, or `both`. |
| `ORCACHI_PORT` | daemon | Listen port. Default `8765`. |
| `ORCACHI_TAILSCALE_IFACE` | daemon | Interface whose IP the daemon binds in `tailscale` mode. Default `tailscale0`. |
| `ORCACHI_LAN_IFACE` | daemon | Same, for `lan` mode. Default `eth0`. |
| `ORCACHI_BIND_HOSTS` | daemon | Fixed IPs to bind, comma separated. Overrides interface selection. The daemon rejects `0.0.0.0`. |
| `ORCACHI_ALLOW_FROM` | daemon | Allowed source networks. Defaults to `100.64.0.0/10` with Tailscale. Required otherwise. |
| `ORCACHI_AUDIO_BACKEND` | daemon | `scrcpy` (code default) or `websocket`. `.env.example` sets `websocket`. |
| `ORCACHI_AUDIO_SINK` | daemon | Virtual sink name. Default `watch_sink`. |
| `ORCACHI_AUDIO_LATENCY_MS` | daemon | Playback buffer toward `watch_mic`. Default `250`. Lower values reduce delay but can crackle on bursty Wi-Fi. |
| `ORCACHI_AUDIO_SOURCE` | daemon | Virtual microphone name. Default `watch_mic`. |
| `ORCACHI_ORCA_APP_ID` | daemon | Wayland `app_id` of Orca's window. Default `orca`. |
| `ORCACHI_ORCA_PROCESS` | daemon | Process name used when Sway cannot be queried. Default `orca-ide`. |
| `ORCACHI_CAPTURE_MATCH` | daemon | Fragments that mark Orca's capture stream. Default `orca`. |
| `ORCACHI_LOCK_PROCESSES` | daemon | Processes that mean the session is locked. Default `rustlock,swaylock,hyprlock,gtklock,waylock`. |
| `ORCACHI_ORCA_CLI` | daemon | Orca CLI. Default `orca-ide`. |
| `ORCACHI_ORCA_ENVIRONMENTS` | daemon | Extra Orca environments to query (`--environment` selectors, comma separated). Unreachable ones are skipped. |
| `ORCACHI_AGENTS_POLL_SECONDS` | daemon | How long the daemon reuses an agent query. Default `4`. `0` disables agent polling. |
| `ORCACHI_AGENTS_RECENT_MINUTES` | daemon | How long a finished chat stays on the face. Default `30`. |
| `ORCACHI_SHORTCUT_*` | daemon | Orca shortcuts as `mod+mod+key` (`DICTATION`, `CANCEL`, `TAB_NEXT`, `TAB_PREV`, `TAB_RECENT`, `WORKTREE_UP`, `WORKTREE_DOWN`). |
| `ORCACHI_ADB_SERIAL` | daemon | adb serial of the watch. Required for `scrcpy` backend when adb sees more than one device. |
| `ORCACHI_SCRCPY_ARGS` | daemon | Extra arguments for the `scrcpy` backend. |
| `ORCACHI_KEEP_STREAM_OPEN` | daemon | `1` keeps scrcpy running between dictations. Default `0`. |
| `ORCACHI_WARMUP_MS`, `ORCACHI_SCRCPY_STARTUP_S` | daemon | Settling time after scrcpy starts, and how long to wait for its audio. |
| `ORCACHI_LOG_LEVEL` | daemon | Python log level. Default `INFO`. |
| `ORCACHI_PYTHON` | daemon | Interpreter used by `run.sh`. Default `/usr/bin/python3`. |
| `ORCACHI_WATCH_HOSTS` | app | `IP:port` destinations, in order of preference. The app keeps the first that answers `/status`. |
| `ORCACHI_WATCH_PROXY` | app | SOCKS5 proxy for `100.x` destinations, such as `socks5://127.0.0.1:48115`. Empty means no proxy. |
| `ORCACHI_WATCH_AUDIO_SOURCE` | app | `mic` (default), `voice_recognition`, or `unprocessed`. |

## API

Routes need `Authorization: Bearer <token>` and a source address in `ORCACHI_ALLOW_FROM`.

| Method | Route | Effect |
| --- | --- | --- |
| `GET` | `/status` | Returns `dictation`, `orca_running`, `orca_capturing`, `screen_locked`, `mood`, `focus`, `sessions`, and `agents`. |
| `POST` | `/action` | Runs a configured navigation action (`{"action":"tab.next"}`), at most one every 150 ms. |
| `POST` | `/stop` | Ends a dictation. |
| `POST` | `/cancel` | Discards a dictation. Sends no key unless Orca is capturing. |
| `POST` | `/focus` | Selects a chat and asks Orca to show its terminal tab (`{"session":"<id>"}`), at most one every 300 ms. |
| `POST` | `/start`, `/toggle` | Start or toggle dictation. Only with the `scrcpy` backend. |
| `GET` | `/events` | WebSocket that pushes the `/status` body on connect and on each change. |
| `GET` | `/audio` | WebSocket for watch audio. |

### `/audio` protocol

One dictation per session. Add `"mode":"mic"` to the hello for a live microphone session (no Orca shortcut, no pending-audio wait on stop).

Client messages:

1. `{"type":"hello","format":"s16le","rate":16000,"channels":1}`
2. Binary 20 ms PCM frames
3. `{"type":"stop"}` after the last audio frame, or `{"type":"cancel"}`

Daemon messages:

- `{"type":"state","state":"recording"}` when Orca captures
- `{"type":"state","state":"idle"}` when finished
- `{"type":"error","code":"..."}` on errors

Error codes: `orca_closed`, `screen_locked`, `audio_unavailable`, `focus_failed`, `no_capture`, `unknown_action`, `session_not_found`, `switch_failed`, `switch_unsupported`, `rate_limited`, `busy`, `unauthorized`, `forbidden`.
