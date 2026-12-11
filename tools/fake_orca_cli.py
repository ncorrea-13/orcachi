#!/usr/bin/env python3
"""CLI de Orca simulada, para probar el estado de los agentes sin un agente real.

Uso (el demonio la llama como `orca-ide agent list --json [--environment X]`):
  FAKE_AGENTS_FILE=agents.json ORCACHI_ORCA_CLI=tools/fake_orca_cli.py daemon/run.sh

`agents.json` es una lista de agentes; solo `state` es obligatorio:
  [{"state": "working", "repo": "orcachi", "workspace": "main", "title": "Refactor daemon"}]
Los estados válidos son working, blocked, waiting y done. Con `--environment` responde como una VM caída.
También responde `terminal list` y `terminal switch --terminal <handle>`; este último anota el handle en
$FAKE_SWITCH_LOG, para comprobar a qué chat se pidió cambiar.
"""

import json
import os
import sys
import time

args = sys.argv[1:]
command = args[:2]
if command not in (["agent", "list"], ["terminal", "list"], ["terminal", "switch"]):
    print(f"fake_orca_cli: no implementa {args}", file=sys.stderr)
    sys.exit(2)

if "--environment" in args:
    print(json.dumps({"ok": False, "error": {"code": "remote_runtime_unavailable", "message": "simulado"}}))
    sys.exit(1)

path = os.environ.get("FAKE_AGENTS_FILE", "")
try:
    entries = json.load(open(path)) if path and os.path.exists(path) else []
except ValueError:
    entries = []

now = int(time.time() * 1000)

if command == ["terminal", "switch"]:
    handle = args[args.index("--terminal") + 1] if "--terminal" in args else ""
    log = os.environ.get("FAKE_SWITCH_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(handle + "\n")
    print(json.dumps({"id": "fake", "ok": True, "result": {"switched": handle}}))
    sys.exit(0)

if command == ["terminal", "list"]:
    terminals = [
        {"handle": f"term_fake{i}", "tabId": f"tab{i}", "leafId": f"leaf{i}", "title": e.get("title")}
        for i, e in enumerate(entries)
    ]
    print(json.dumps({"id": "fake", "ok": True, "result": {"terminals": terminals}}))
    sys.exit(0)

rows = [
    {
        "orcaSessionId": f"fake-{i}",
        "kind": e.get("kind", "terminal"),
        "agent": e.get("agent", "claude"),
        "state": e["state"],
        "worktreeId": f"fake::/tmp/{e.get('repo', 'repo')}",
        "workspace": e.get("workspace", "main"),
        "repo": e.get("repo", "repo"),
        "hostId": "local",
        "paneKey": f"tab{i}:leaf{i}",
        "title": e.get("title"),
        "lastAssistantMessage": "contenido que no debe llegar al reloj",
        "updatedAt": e.get("updatedAt", now - i),
    }
    for i, e in enumerate(entries)
]
print(json.dumps({"id": "fake", "ok": True, "result": {"agents": rows, "truncated": False}}))
