"""Estado de los agentes de Orca (PLAN §8.1): de `orca agent list --json` salen el mood y el chat a mostrar."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .config import Config
from .sysutil import run

log = logging.getLogger("orcachi.agents")

ATTENTION = ("blocked", "waiting")
CELEBRATE_S = 4.0
# Si la consulta anterior es más vieja que esto, una transición working -> done puede haber pasado hace rato.
MAX_GAP_FOR_CELEBRATION_S = 60.0
LOCAL_TIMEOUT_S = 6.0
REMOTE_TIMEOUT_S = 8.0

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

    def public(self) -> dict[str, Any]:
        """Lo que se le muestra al reloj: sin el último mensaje del agente."""
        return {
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


def agent_mood(agents: list[Agent] | tuple[Agent, ...], celebrating: bool) -> str | None:
    if any(a.state in ATTENTION for a in agents):
        return "waiting"
    if celebrating:
        return "celebrating"
    if any(a.state == "working" for a in agents):
        return "working"
    return None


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
        self._lock = asyncio.Lock()
        self._agents: tuple[Agent, ...] = ()
        self._fetched_at: float | None = None
        self._working: set[tuple[str, str]] = set()
        self._celebrate_until = 0.0
        self._warned: dict[str, str] = {}

    @property
    def enabled(self) -> bool:
        return self.cfg.agents_poll_seconds > 0

    def _snapshot(self) -> Snapshot:
        now = self._clock()
        agents = self._agents
        focus = pick_focus(agents, int(self._wall() * 1000), self.cfg.agents_recent_minutes)
        return Snapshot(
            agents=agents,
            focus=focus,
            mood=agent_mood(agents, celebrating=now < self._celebrate_until),
            counts=count_states(agents),
        )

    async def snapshot(self, active: bool = True) -> Snapshot:
        """`active` es falso con Orca cerrado o la sesión bloqueada: no se gasta una consulta."""
        if not self.enabled or not active:
            return Snapshot()
        async with self._lock:
            now = self._clock()
            if self._fetched_at is None or now - self._fetched_at >= self.cfg.agents_poll_seconds:
                await self._refresh(now)
            return self._snapshot()

    async def _fetch(self, selector: str) -> list[Agent]:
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
        return agents

    async def _refresh(self, now: float) -> None:
        selectors = ["local", *self.cfg.orca_environments]
        results = await asyncio.gather(*(self._fetch(s) for s in selectors))
        agents = tuple(a for group in results for a in group)

        working_now = {(a.host, a.session_id) for a in agents if a.state == "working"}
        finished = {(a.host, a.session_id) for a in agents if a.state == "done"} & self._working
        fresh = self._fetched_at is not None and now - self._fetched_at <= MAX_GAP_FOR_CELEBRATION_S
        if finished and fresh:
            self._celebrate_until = now + CELEBRATE_S
        self._working = working_now
        self._agents = agents
        self._fetched_at = now
