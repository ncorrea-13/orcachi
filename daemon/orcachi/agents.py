"""Estado de los agentes de Orca (PLAN §8.1): de `orca agent list --json` salen el mood y el chat a mostrar."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .config import Config
from .errors import OrcachiError
from .sysutil import run

log = logging.getLogger("orcachi.agents")

ATTENTION = ("blocked", "waiting")
CELEBRATE_S = 4.0
# Si la consulta anterior es más vieja que esto, una transición working -> done puede haber pasado hace rato.
MAX_GAP_FOR_CELEBRATION_S = 60.0
LOCAL_TIMEOUT_S = 6.0
REMOTE_TIMEOUT_S = 8.0
SWITCH_TIMEOUT_S = 10.0
TERMINALS_TTL_S = 60.0
# `/status` no espera a un entorno lento más que esto: responde con lo último que sabe y el refresco sigue de fondo.
SNAPSHOT_WAIT_S = 1.5
# Cuánto se sigue mostrando lo último que dijo un entorno que dejó de responder.
STALE_AFTER_S = 60.0
# Lo que se elige desde el reloj manda sobre la elección automática durante este tiempo.
SELECTION_TTL_S = 300.0
MAIN_WORKSPACES = ("main", "master")

Runner = Callable[..., Awaitable[tuple[int, str, str]]]


@dataclass(frozen=True)
class Agent:
    session_id: str
    agent: str
    state: str
    repo: str | None
    workspace: str | None
    title: str | None
    updated_at: int
    host: str
    kind: str = "terminal"
    pane_key: str | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.host, self.session_id)

    @property
    def project(self) -> str | None:
        """Proyecto y, si no es el principal, el worktree: `repo` o `repo/workspace`."""
        if not self.repo:
            return None
        if not self.workspace or self.workspace in MAIN_WORKSPACES:
            return self.repo
        return f"{self.repo}/{self.workspace}"

    def session(self) -> dict[str, Any]:
        """Fila de la lista de sesiones del reloj."""
        return {"id": self.session_id, "project": self.project, "title": self.title, "state": self.state, "agent": self.agent}

    def public(self) -> dict[str, Any]:
        """Lo que se le muestra al reloj: sin el último mensaje del agente."""
        return {
            "id": self.session_id,
            "project": self.project,
            "repo": self.repo,
            "workspace": self.workspace,
            "title": self.title,
            "state": self.state,
            "agent": self.agent,
            "host": self.host,
        }


@dataclass(frozen=True)
class Snapshot:
    agents: tuple[Agent, ...] = ()
    sessions: tuple[Agent, ...] = ()
    focus: Agent | None = None
    mood: str | None = None
    counts: dict[str, int] = field(default_factory=lambda: {"working": 0, "attention": 0, "done": 0})


def parse_agents(payload: Any, host: str) -> list[Agent]:
    if not isinstance(payload, dict) or not payload.get("ok"):
        return []
    rows = (payload.get("result") or {}).get("agents")
    if not isinstance(rows, list):
        return []
    agents = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("state") or not row.get("orcaSessionId"):
            continue
        agents.append(
            Agent(
                session_id=str(row["orcaSessionId"]),
                agent=str(row.get("agent") or row.get("kind") or "agent"),
                state=str(row["state"]),
                repo=row.get("repo"),
                workspace=row.get("workspace"),
                title=row.get("title"),
                updated_at=int(row.get("updatedAt") or 0),
                host=host,
                kind=str(row.get("kind") or "terminal"),
                pane_key=row.get("paneKey"),
            )
        )
    return agents


def pick_focus(agents: list[Agent] | tuple[Agent, ...], now_ms: int, recent_minutes: int) -> Agent | None:
    """El chat a mostrar: el que necesita a una persona, si no el que trabaja, si no el último que terminó."""
    attention = [a for a in agents if a.state in ATTENTION]
    if attention:
        return max(attention, key=lambda a: a.updated_at)
    working = [a for a in agents if a.state == "working"]
    if working:
        return max(working, key=lambda a: a.updated_at)
    window = recent_minutes * 60_000
    recent = [a for a in agents if a.state == "done" and now_ms - a.updated_at <= window]
    return max(recent, key=lambda a: a.updated_at, default=None)


def agent_mood(focus: Agent | None, celebrating: bool) -> str | None:
    """El mood sigue al chat en foco: otro chat que trabaja no pinta de trabajando a uno terminado."""
    if focus is None:
        return None
    if focus.state in ATTENTION:
        return "waiting"
    if celebrating:
        return "celebrating"
    if focus.state == "working":
        return "working"
    return None


def order_sessions(agents: list[Agent] | tuple[Agent, ...]) -> tuple[Agent, ...]:
    """Del más reciente al más viejo, para recorrerlos con el bisel. El reloj congela este orden mientras se navega."""
    return tuple(sorted(agents, key=lambda a: (-a.updated_at, a.host, a.session_id)))


def count_states(agents: list[Agent] | tuple[Agent, ...]) -> dict[str, int]:
    return {
        "working": sum(a.state == "working" for a in agents),
        "attention": sum(a.state in ATTENTION for a in agents),
        "done": sum(a.state == "done" for a in agents),
    }


class AgentWatcher:
    """Consulta a Orca solo cuando alguien pregunta: cada consulta cuesta ~0,5 s de CPU (lanza un Node)."""

    def __init__(
        self,
        cfg: Config,
        runner: Runner = run,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self.cfg = cfg
        self._run = runner
        self._clock = clock
        self._wall = wall
        self._agents: tuple[Agent, ...] = ()
        self._fetched_at: float | None = None
        self._by_host: dict[str, tuple[tuple[Agent, ...], float]] = {}
        self._host_at: dict[str, float] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._working: set[tuple[str, str]] = set()
        self._celebrate_until: dict[tuple[str, str], float] = {}
        self._warned: dict[str, str] = {}
        self._terminals: dict[str, tuple[float, dict[str, str]]] = {}
        self._selected: tuple[str, str] | None = None
        self._selected_at = 0.0

    @property
    def enabled(self) -> bool:
        return self.cfg.agents_poll_seconds > 0

    def _snapshot(self) -> Snapshot:
        now = self._clock()
        agents = self._agents
        focus = self._selected_agent(now) or pick_focus(
            agents, int(self._wall() * 1000), self.cfg.agents_recent_minutes
        )
        return Snapshot(
            agents=agents,
            sessions=order_sessions(agents),
            focus=focus,
            mood=agent_mood(focus, celebrating=focus is not None and now < self._celebrate_until.get(focus.key, 0.0)),
            counts=count_states(agents),
        )

    def _selected_agent(self, now: float) -> Agent | None:
        if self._selected is None or now - self._selected_at > SELECTION_TTL_S:
            return None
        return next((a for a in self._agents if a.key == self._selected), None)

    def select(self, session_id: str) -> Agent:
        """Fija el chat en foco. Lanza `session_not_found` si ya no está en la última consulta."""
        agent = next((a for a in self._agents if a.session_id == session_id), None)
        if agent is None:
            raise OrcachiError("session_not_found", 404, "esa sesión ya no está en Orca")
        self._selected = agent.key
        self._selected_at = self._clock()
        return agent

    async def _terminal_handle(self, agent: Agent, refresh: bool) -> str | None:
        """Handle de la terminal del agente. `terminal list` cuesta ~1 s, así que se reutiliza un rato."""
        now = self._clock()
        cached = self._terminals.get(agent.host)
        if refresh or cached is None or now - cached[0] > TERMINALS_TTL_S:
            env = [] if agent.host == "local" else ["--environment", agent.host]
            rc, out, err = await self._run(self.cfg.orca_cli, "terminal", "list", "--json", *env, timeout=LOCAL_TIMEOUT_S)
            if rc != 0:
                raise OrcachiError("switch_failed", 502, (err.strip() or f"terminal list rc={rc}")[:120])
            try:
                terminals = json.loads(out)["result"]["terminals"]
            except (ValueError, KeyError, TypeError):
                raise OrcachiError("switch_failed", 502, "respuesta ilegible de terminal list") from None
            cached = (now, {f"{t.get('tabId')}:{t.get('leafId')}": t.get("handle") for t in terminals})
            self._terminals[agent.host] = cached
        return cached[1].get(agent.pane_key or "")

    async def switch(self, agent: Agent) -> None:
        """Pide a Orca que muestre la pestaña del agente: `agent.paneKey` es `tabId:leafId` de una terminal."""
        if agent.kind != "terminal" or not agent.pane_key:
            raise OrcachiError("switch_unsupported", 422, f"no sé enfocar un agente de tipo {agent.kind}")
        env = [] if agent.host == "local" else ["--environment", agent.host]
        failure = ""
        # Con la lista reutilizada puede faltar una terminal nueva o sobrar una cerrada: se reintenta con una lista fresca.
        for refresh in (False, True):
            handle = await self._terminal_handle(agent, refresh)
            if not handle:
                continue
            rc, _, err = await self._run(
                self.cfg.orca_cli, "terminal", "switch", "--terminal", handle, *env, timeout=SWITCH_TIMEOUT_S
            )
            if rc == 0:
                return
            failure = (err.strip() or f"terminal switch rc={rc}")[:120]
        if failure:
            raise OrcachiError("switch_failed", 502, failure)
        raise OrcachiError("session_not_found", 404, "la terminal de ese agente ya no está abierta")

    async def snapshot(self, active: bool = True) -> Snapshot:
        """`active` es falso con Orca cerrado o la sesión bloqueada: no se gasta una consulta.

        Cada entorno se consulta por separado y de fondo: una VM caída no demora a los demás ni a `/status`.
        """
        if not self.enabled or not active:
            return Snapshot()
        now = self._clock()
        waiting: list[asyncio.Task[None]] = []
        for selector in ["local", *self.cfg.orca_environments]:
            task = self._tasks.get(selector)
            if task is not None and not task.done():
                waiting.append(task)
                continue
            last = self._host_at.get(selector)
            if last is None or now - last >= self.cfg.agents_poll_seconds:
                self._host_at[selector] = now
                task = asyncio.ensure_future(self._refresh_host(selector, now))
                self._tasks[selector] = task
                waiting.append(task)
        if waiting:
            await asyncio.wait(waiting, timeout=SNAPSHOT_WAIT_S)
        return self._snapshot()

    async def _fetch(self, selector: str) -> list[Agent] | None:
        argv = [self.cfg.orca_cli, "agent", "list", "--json"]
        timeout = LOCAL_TIMEOUT_S
        if selector != "local":
            argv += ["--environment", selector]
            timeout = REMOTE_TIMEOUT_S
        rc, out, err = await self._run(*argv, timeout=timeout)
        problem = ""
        agents: list[Agent] = []
        if rc != 0:
            problem = (err.strip() or f"rc={rc}")[:120]
        else:
            try:
                payload = json.loads(out)
            except ValueError:
                payload = None
                problem = "salida que no es JSON"
            if not problem:
                agents = parse_agents(payload, selector)
                if not agents and isinstance(payload, dict) and not payload.get("ok"):
                    error = payload.get("error") or {}
                    problem = str(error.get("code") or "error")[:120]
        # Un entorno caído (por ejemplo una VM apagada) se avisa una vez y no frena a los demás.
        if problem and self._warned.get(selector) != problem:
            log.warning("no pude consultar los agentes de %s: %s", selector, problem)
        if not problem and selector in self._warned:
            log.info("los agentes de %s volvieron a responder", selector)
        if problem:
            self._warned[selector] = problem
        else:
            self._warned.pop(selector, None)
        return None if problem else agents

    async def _refresh_host(self, selector: str, now: float) -> None:
        try:
            agents = await self._fetch(selector)
        except Exception:  # una tarea de fondo no debe morir en silencio
            log.exception("falló la consulta de agentes de %s", selector)
            agents = None
        if agents is not None:
            self._by_host[selector] = (tuple(agents), now)
        self._apply(self._clock())

    def _apply(self, now: float) -> None:
        """Junta lo último de cada entorno y detecta quién terminó de trabajar (para celebrar)."""
        agents = tuple(
            a for group, at in self._by_host.values() if now - at <= STALE_AFTER_S for a in group
        )
        working_now = {(a.host, a.session_id) for a in agents if a.state == "working"}
        finished = {(a.host, a.session_id) for a in agents if a.state == "done"} & self._working
        fresh = self._fetched_at is not None and now - self._fetched_at <= MAX_GAP_FOR_CELEBRATION_S
        if fresh:
            for key in finished:
                self._celebrate_until[key] = now + CELEBRATE_S
        self._celebrate_until = {k: t for k, t in self._celebrate_until.items() if t > now}
        self._working = working_now
        self._agents = agents
        self._fetched_at = now
