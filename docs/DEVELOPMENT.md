# Development

## Tests

```bash
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v
```

The tests use no network and no real Orca.

## Run locally

```bash
daemon/run.sh --check   # validate config and environment
daemon/run.sh           # run the daemon
```

Useful tools:

- `tools/fake_watch.py` plays a raw 16 kHz PCM file against `/audio`.
- `tools/fake_orca_cli.py` fakes the Orca CLI. Use with `ORCACHI_ORCA_CLI` and `FAKE_AGENTS_FILE`.
- `tools/watch_agents.py` prints agent state transitions as the daemon sees them.
- `tools/net-check.sh` checks the watch/network path.

Fake-agent example:

```bash
echo '[{"state":"waiting","repo":"proj","title":"Fix the login test"}]' > /tmp/agents.json
FAKE_AGENTS_FILE=/tmp/agents.json ORCACHI_ORCA_CLI=tools/fake_orca_cli.py daemon/run.sh
```

## Watch app

```bash
wear-app/build.sh
wear-app/install.sh
```

The build uses Podman and the Gradle wrapper in `wear-app/`. The first build downloads Gradle, the Android SDK platform, and dependencies.

Debug builds accept forced mood/gesture broadcasts:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood listening
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es behavior glasses
```

## Project layout

- `daemon/`: Python/aiohttp daemon
- `wear-app/`: Wear OS app (Kotlin, Compose)
- `pipewire/`: PipeWire virtual microphone config
- `tools/`: local test helpers
- `docs/PLAN.md`: design notes and measurements (Spanish)
