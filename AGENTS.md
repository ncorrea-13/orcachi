# AGENTS.md - orcachi

## What it is

A watch (Galaxy Watch5 Pro) on the desk that works as a microphone and dictation button for Orca, with an animated face (Orquita) that shows agent state. Two parts:

- `daemon/`: Python 3.11+ with aiohttp. Runs on the notebook, receives the watch audio, plays it into a virtual PipeWire microphone and talks to Orca.
- `wear-app/`: Kotlin and Jetpack Compose for Wear OS. Captures the microphone, draws the face and sends gestures.

Context, decisions and measurements: `docs/PLAN.md` (Spanish). Usage and install: `README.md` (Spanish copy in `README.es.md`). Face reference art: `docs/estados.svg`. App icon: `docs/icon.svg`.

## Working rules

1. **Test on the real watch before calling anything done.** Screenshots (`adb exec-out screencap`), the daemon log and `adb logcat` are the proof. "It compiles" and "tests pass" do not cover the app.
2. **One change, one commit.** Conventional Commits in English, past tense, with scope (`feat(daemon): added ...`). No AI attribution. Validate before committing.
3. **Nothing personal in the repo.** IPs, the adb serial and the token live only in `.env` (git-ignored). Examples use the `.env.example` placeholders (`100.64.0.1`, `192.168.1.50`).
4. **All configuration goes through `ORCACHI_*`.** A new variable goes in `config.py`, `.env.example` and the table of both READMEs.
5. **Both READMEs change together** (English and Spanish), same content. Style: active voice, no adverbs, no long dashes.
6. **If the code and `docs/PLAN.md` disagree, the code wins.** Fix the plan or append a dated note.
7. **Code comments and log messages are in Spanish**, like the rest of the repo. The watch UI is in English. This file is in English on purpose, to save tokens.

## Run

```bash
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v   # 67 tests, no network, no real Orca
daemon/run.sh --check                                                  # effective config and what is missing
daemon/run.sh                                                          # run the daemon
wear-app/build.sh && wear-app/install.sh                               # APK built in Podman, installed over adb
```

- The daemon uses the system Python (`/usr/bin/python3`), which has aiohttp. There is no venv. The declared floor is `aiohttp>=3.9` because the system package is older than PyPI; CI tests against the latest.
- One daemon per session (lock at `/run/user/1000/orcachi.lock`). Sway starts it from `~/.config/sway/startup`, log in `~/.cache/orcachi/daemon.log`.
- To restart it: `kill`, wait for it to exit, then launch. A `SIGTERM` sometimes takes over 12 s and needs `kill -9`.
- The build uses Podman and needs `nft` on the PATH (`export PATH=$PATH:/usr/sbin:/sbin`). It takes 2 to 6 minutes.
- Gradle comes from the wrapper in `wear-app/` (version and SHA-256 pinned). The container keeps it in the `orcachi_gradle-cache` volume.

## CI and releases

- `.github/workflows/ci.yml`: on push to `main` and on pull requests, daemon tests (Python 3.11 and 3.13) and a debug APK build.
- `.github/workflows/release.yml`: pushing a `v*` tag tests, builds the APK (`versionName` from the tag, `versionCode` from the run number) and publishes a GitHub release with the APK, authenticated with the `RELEASE_TOKEN` repository secret. The release APK carries no token or hosts: the user configures it over adb (`ConfigReceiver`). It is signed with a throwaway CI debug key, so it cannot update a locally built APK.
- `.github/dependabot.yml`: weekly, grouped by block. Gradle: `androidx`, `kotlin`, `android-build`, `networking`. pip: one `python` group. Actions: one `actions` group.
- Gradle versions live in `wear-app/build.gradle` (plugins), `wear-app/app/build.gradle.kts` (libraries) and `wear-app/gradle/wrapper/gradle-wrapper.properties`.

## Test tools (`tools/`)

- `fake_orca_cli.py`: simulates the Orca CLI. Use with `ORCACHI_ORCA_CLI` and `FAKE_AGENTS_FILE` (JSON list of agents, re-read on every query).
- `fake_watch.py`: simulated watch that sends PCM audio to `/audio`.
- `watch_agents.py`: records agent state transitions as the daemon sees them. `ORCACHI_ORCA_ENVIRONMENTS=vm` adds environments.
- `net-check.sh`: checks the watch network path.

Driving the real watch over adb:

```bash
adb -s $ORCACHI_ADB_SERIAL shell input motionevent DOWN 225 225; sleep 1.2; adb ... motionevent UP 225 225   # long press: microphone mode
adb ... shell input tap 225 225                                                                                # tap: dictation, or turns the microphone off
adb ... shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood waiting      # force a face (debug build only)
```

The first gesture after waking the watch is sometimes lost: confirm with a screenshot or `pgrep pw-cat`.

## Architecture in brief

- **Audio:** the watch sends s16le PCM at 16 kHz over a WebSocket (`/audio`). The daemon plays it with `pw-cat` into `watch_sink`, and Orca reads `watch_mic`. The `pw-cat` buffer (`ORCACHI_AUDIO_LATENCY_MS`, 250) absorbs the watch Wi-Fi bursts. A smaller buffer sounds like static.
- **Two modes on `/audio`:** dictation (presses Orca's shortcut at start and stop) and microphone (`"mode":"mic"` in the hello: streams only, never touches Orca).
- **State:** the watch opens `/events` (WebSocket) and gets the `/status` body on connect and whenever it changes. It reconnects if the channel drops.
- **Agents:** `agents.py` queries `orca-ide agent list --json` per environment (`local` plus `ORCACHI_ORCA_ENVIRONMENTS`). Each environment refreshes in the background on its own, and `/status` waits at most 1.5 s. A slow VM must not stall the response.
- **Mood per chat:** the face takes its mood from the focused chat (the one picked on the watch, else `pick_focus`), not from all agents together.
- **Chat switch:** `POST /focus` runs `terminal switch` in Orca (about 2.5 s, all of it Orca). It only works for agents in a terminal tab.
- **Network:** the watch reaches the daemon over Tailscale through TailSocks (SOCKS5 on the watch at `127.0.0.1:48115`) or over LAN. The daemon listens only on the chosen interface IPs, with a token and a source allowlist.
- **Gestures:** tap = dictation, long press (0.45 s) = microphone mode, drag around the ring or two-finger swipe = switch chat. No bezel, on purpose.

## Gotchas

- **No `grep`:** use `rg`.
- **Orca CLI `terminal list` and `terminal switch` are slow** (0.7 to 2.5 s). The daemon reuses the terminal list for 60 s.
- **Orca does not report the active tab.** "Focused chat" means the one picked on the watch.
- **The watch is stripped down:** 53 packages are disabled with `pm disable-user`. The previous state and the revert scripts are in `~/Projects/things/dotfiles/local/android-debloat/watch5pro-orcachi/` (outside this repo). Do not disable Play Services, `wearable.app`, sysui, networking or TailSocks.
- **zsh:** `$var:name` is a modifier, use `${var}:name`. A variable holding a command with spaces (`A="adb -s X"`) does not expand as a command: use a function.
- **`pkill -f` can kill your own command.** Find the PID with `ps -eo pid,args | awk` and kill by number.
- **Audio tests:** you cannot measure `watch_mic` quality without real voice. A tone from the speakers does not reach the watch.
- **Orca's port 6768** (`orca-ide`) listens on `0.0.0.0`. The notebook `ufw` allows only `tailscale0` and `docker0`.

## Do not

- Bind the daemon to `0.0.0.0` or accept actions outside the allowlist (`/action` serves only the configured ones).
- Send `Escape` to Orca outside a dictation: in a terminal it interrupts the agent.
- Add polling on the watch: state arrives through `/events`.
- Touch or print `.env`. It holds the token.
- Push or publish without being asked. The repo has no remote.

## Open items

- Real Claude Code and Codex runs (only OpenCode is verified).
- OpenCode permission event (`PermissionRequest`): the question tool was tested, the permission prompt was not.
- Sway autostart has not been tested with a real session restart.
- Confirm with real voice that the microphone interference is gone.
- Publish the repo.
