#!/usr/bin/env python3
"""Muestra cada cambio de estado de los agentes de Orca, tal como lo vería el demonio.

Sirve para comprobar qué estados informa un agente real (por ejemplo OpenCode) mientras lo usás:

  tools/watch_agents.py 120          # observa 120 s (por defecto 90)
  ORCACHI_ORCA_ENVIRONMENTS=vm tools/watch_agents.py   # y también los agentes de ese entorno

Imprime una línea por cada transición de una sesión, con el mood y el chat en foco que resultarían.
Usa la CLI de ORCACHI_ORCA_CLI (por defecto `orca-ide`), así que también anda con tools/fake_orca_cli.py.
"""

import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "daemon"))

from orcachi.agents import agent_mood, parse_agents, pick_focus  # noqa: E402
from orcachi.sysutil import run  # noqa: E402

POLL_S = 0.6
CLI = os.environ.get("ORCACHI_ORCA_CLI", "orca-ide")
ENVIRONMENTS = [e.strip() for e in os.environ.get("ORCACHI_ORCA_ENVIRONMENTS", "").split(",") if e.strip()]


async def main(seconds: float) -> int:
    import json

    started = time.monotonic()
    known: dict[str, str] = {}
    seen: dict[str, list[str]] = {}
    last_summary = None
    polls = failures = 0
    print(f"observando {seconds:.0f} s con `{CLI} agent list --json` (cada {POLL_S} s)\n", flush=True)

    while time.monotonic() - started < seconds:
        polls += 1
        agents = []
        for host in ["local", *ENVIRONMENTS]:
            extra = [] if host == "local" else ["--environment", host]
            rc, out, err = await run(CLI, "agent", "list", "--json", *extra, timeout=8)
            if rc != 0:
                failures += 1
                if failures == 1:
                    print(f"[{time.monotonic() - started:6.1f}s] la CLI falló ({host}): {(err or out).strip()[:100]}", flush=True)
                continue
            try:
                agents += parse_agents(json.loads(out), host)
            except ValueError:
                continue
        elapsed = time.monotonic() - started

        current = {a.session_id: a for a in agents}
        for sid, agent in current.items():
            name = f"{agent.project or '?'} | {agent.title or '(sin título)'}"
            if known.get(sid) != agent.state:
                before = known.get(sid, "(nueva)")
                print(f"[{elapsed:6.1f}s] {name:48.48s} {before:>9} -> {agent.state}", flush=True)
                seen.setdefault(name, []).append(agent.state)
                known[sid] = agent.state
        for sid in set(known) - set(current):
            print(f"[{elapsed:6.1f}s] (sesión cerrada) {sid[:8]}", flush=True)
            known.pop(sid)

        focus = pick_focus(agents, int(time.time() * 1000), 30)
        mood = agent_mood(focus, celebrating=False) or "idle"
        summary = (mood, focus.project if focus else None, focus.title if focus else None)
        if summary != last_summary:
            print(f"          -> el reloj mostraría: mood={mood}  chat={summary[1]} / {summary[2]}", flush=True)
            last_summary = summary
        await asyncio.sleep(POLL_S)

    print(f"\n{polls} consultas, {failures} fallidas. Estados vistos por sesión:")
    for name, states in seen.items():
        print(f"  {name}: {' -> '.join(states)}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(float(sys.argv[1]) if len(sys.argv) > 1 else 90.0)))
