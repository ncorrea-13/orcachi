#!/usr/bin/env python3
"""CLI de Orca simulada, para probar el estado de los agentes sin un agente real.

Uso (el demonio la llama como `orca-ide agent list --json [--environment X]`):
  FAKE_AGENTS_FILE=agents.json ORCACHI_ORCA_CLI=tools/fake_orca_cli.py daemon/run.sh

`agents.json` es una lista de agentes; solo `state` es obligatorio:
  [{"state": "working", "repo": "orcachi", "workspace": "main", "title": "Refactor daemon"}]
Los estados válidos son working, blocked, waiting y done. Con `--environment` responde como una VM caída.
"""

import json
import os
import sys
import time

args = sys.argv[1:]
if args[:2] != ["agent", "list"]:
    print(f"fake_orca_cli: solo implementa `agent list`, recibió {args}", file=sys.stderr)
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
rows = [
    {
        "orcaSessionId": f"fake-{i}",
        "kind": "terminal",
        "agent": e.get("agent", "claude"),
        "state": e["state"],
        "worktreeId": f"fake::/tmp/{e.get('repo', 'repo')}",
        "workspace": e.get("workspace", "main"),
        "repo": e.get("repo", "repo"),
        "hostId": "local",
        "paneKey": f"fake:{i}",
        "title": e.get("title"),
        "lastAssistantMessage": "contenido que no debe llegar al reloj",
        "updatedAt": e.get("updatedAt", now - i),
    }
    for i, e in enumerate(entries)
]
print(json.dumps({"id": "fake", "ok": True, "result": {"agents": rows, "truncated": False}}))
