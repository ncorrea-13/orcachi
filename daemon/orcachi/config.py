"""Configuración del demonio: todo viene de variables de entorno ORCACHI_*."""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import shlex
from dataclasses import dataclass
from typing import Mapping

PREFIX = "ORCACHI_"
MIN_TOKEN_LEN = 32
MODES = ("tailscale", "lan", "both")
AUDIO_BACKENDS = ("scrcpy", "websocket")
TAILSCALE_CGNAT = "100.64.0.0/10"

MODIFIERS = frozenset({"shift", "capslock", "ctrl", "logo", "win", "alt", "altgr"})
KEY_RE = re.compile(r"^[A-Za-z0-9_]+$")
NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
IFACE_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,15}$")
SERIAL_RE = re.compile(r"^[A-Za-z0-9_.:\-]*$")
PATH_RE = re.compile(r"^[A-Za-z0-9_./\-]+$")
SELECTOR_RE = re.compile(r"^[A-Za-z0-9_.:@/\-]+$")

# Defaults de Orca en Linux (PLAN §2). Se cambian con ORCACHI_SHORTCUT_<ACCION>.
DEFAULT_SHORTCUTS = {
    "dictation": "ctrl+e",
    # Escape suelto cancela el dictado en curso y descarta la grabación (Orca: use-dictation-controls.ts).
    # Fuera de un dictado interrumpe al agente de la terminal, por eso no es una acción de navegación.
    "cancel": "Escape",
    "tab.next": "ctrl+shift+bracketright",
    "tab.prev": "ctrl+shift+bracketleft",
    "tab.recent": "ctrl+Tab",
    "worktree.up": "ctrl+shift+Up",
    "worktree.down": "ctrl+shift+Down",
}

DEFAULT_LOCK_PROCESSES = "rustlock,swaylock,hyprlock,gtklock,waylock"

DEFAULT_SCRCPY_ARGS = (
    "--no-video --no-window --no-control --audio-source=mic "
    "--audio-codec=raw --audio-buffer=50"
)


NOT_NAVIGATION = frozenset({"dictation", "cancel"})


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Shortcut:
    mods: tuple[str, ...]
    key: str

    @classmethod
    def parse(cls, text: str) -> "Shortcut":
        parts = [p.strip() for p in text.split("+")]
        if not parts or any(not p for p in parts):
            raise ValueError(f"atajo vacío o mal formado: {text!r}")
        *mods, key = parts
        mods = [m.lower() for m in mods]
        bad = [m for m in mods if m not in MODIFIERS]
        if bad:
            raise ValueError(f"modificador desconocido {bad} (válidos: {sorted(MODIFIERS)})")
        if not KEY_RE.match(key):
            raise ValueError(f"nombre de tecla inválido: {key!r}")
        return cls(tuple(mods), key)


@dataclass(frozen=True)
class Config:
    token: str
    port: int
    network_mode: str
    tailscale_iface: str
    lan_iface: str
    bind_hosts: tuple[str, ...]
    allow_from: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]
    orca_app_id: str
    orca_process: str
    lock_processes: tuple[str, ...]
    orca_cli: str
    orca_environments: tuple[str, ...]
    agents_poll_seconds: int
    agents_recent_minutes: int
    audio_backend: str
    sink: str
    source: str
    scrcpy_args: tuple[str, ...]
    adb_serial: str
    keep_stream_open: bool
    audio_latency_ms: int
    warmup_ms: int
    scrcpy_startup_s: int
    capture_match: tuple[str, ...]
    shortcuts: dict[str, Shortcut]
    log_level: str

    @property
    def action_names(self) -> tuple[str, ...]:
        return tuple(name for name in self.shortcuts if name not in NOT_NAVIGATION)

    @classmethod
    def load(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        problems: list[str] = []

        def get(name: str, default: str = "") -> str:
            return env.get(PREFIX + name, default).strip()

        def integer(name: str, default: int, lo: int, hi: int) -> int:
            raw = get(name, str(default))
            try:
                value = int(raw)
            except ValueError:
                problems.append(f"{PREFIX}{name} debe ser un entero, no {raw!r}")
                return default
            if not lo <= value <= hi:
                problems.append(f"{PREFIX}{name} fuera de rango ({lo}..{hi}): {value}")
            return value

        def name_of(name: str, default: str, pattern: re.Pattern[str]) -> str:
            value = get(name, default)
            if not pattern.match(value):
                problems.append(f"{PREFIX}{name} tiene caracteres no permitidos: {value!r}")
            return value

        token = get("TOKEN")
        if len(token) < MIN_TOKEN_LEN:
            problems.append(
                f"{PREFIX}TOKEN falta o tiene menos de {MIN_TOKEN_LEN} caracteres "
                "(generar uno con: daemon/run.sh --gen-token)"
            )

        mode = get("NETWORK_MODE", "tailscale")
        if mode not in MODES:
            problems.append(f"{PREFIX}NETWORK_MODE debe ser uno de {MODES}, no {mode!r}")

        bind_hosts: list[str] = []
        for raw in filter(None, (h.strip() for h in get("BIND_HOSTS").split(","))):
            try:
                ip = ipaddress.ip_address(raw)
            except ValueError:
                problems.append(f"{PREFIX}BIND_HOSTS: {raw!r} no es una IP")
                continue
            if ip.is_unspecified:
                problems.append(f"{PREFIX}BIND_HOSTS: nunca se escucha en {raw} (todas las interfaces)")
            else:
                bind_hosts.append(str(ip))

        raw_allow = env.get(PREFIX + "ALLOW_FROM")
        if raw_allow is None and mode == "tailscale":
            raw_allow = TAILSCALE_CGNAT
        networks = []
        if not raw_allow or not raw_allow.strip():
            problems.append(
                f"{PREFIX}ALLOW_FROM es obligatorio con NETWORK_MODE={mode} "
                "(IP o red del reloj, ej. 192.168.1.50/32)"
            )
        else:
            for raw in filter(None, (n.strip() for n in raw_allow.split(","))):
                try:
                    networks.append(ipaddress.ip_network(raw, strict=False))
                except ValueError:
                    problems.append(f"{PREFIX}ALLOW_FROM: {raw!r} no es una IP ni una red")

        shortcuts: dict[str, Shortcut] = {}
        for action, default in DEFAULT_SHORTCUTS.items():
            var = "SHORTCUT_" + action.upper().replace(".", "_")
            try:
                shortcuts[action] = Shortcut.parse(get(var, default))
            except ValueError as exc:
                problems.append(f"{PREFIX}{var}: {exc}")

        backend = get("AUDIO_BACKEND", "scrcpy")
        if backend not in AUDIO_BACKENDS:
            problems.append(f"{PREFIX}AUDIO_BACKEND debe ser uno de {AUDIO_BACKENDS}, no {backend!r}")

        environments = tuple(s.strip() for s in get("ORCA_ENVIRONMENTS").split(",") if s.strip())
        for selector in environments:
            if not SELECTOR_RE.match(selector):
                problems.append(f"{PREFIX}ORCA_ENVIRONMENTS: selector con caracteres no permitidos: {selector!r}")

        level = get("LOG_LEVEL", "INFO").upper()
        if level not in logging.getLevelNamesMapping():
            problems.append(f"{PREFIX}LOG_LEVEL inválido: {level!r}")
            level = "INFO"

        cfg = cls(
            token=token,
            port=integer("PORT", 8765, 1, 65535),
            network_mode=mode,
            tailscale_iface=name_of("TAILSCALE_IFACE", "tailscale0", IFACE_RE),
            lan_iface=name_of("LAN_IFACE", "eth0", IFACE_RE),
            bind_hosts=tuple(bind_hosts),
            allow_from=tuple(networks),
            orca_app_id=name_of("ORCA_APP_ID", "orca", NAME_RE),
            orca_process=name_of("ORCA_PROCESS", "orca-ide", NAME_RE),
            orca_cli=name_of("ORCA_CLI", "orca-ide", PATH_RE),
            orca_environments=environments,
            agents_poll_seconds=integer("AGENTS_POLL_SECONDS", 4, 0, 600),
            agents_recent_minutes=integer("AGENTS_RECENT_MINUTES", 30, 1, 1440),
            lock_processes=tuple(
                p.strip() for p in get("LOCK_PROCESSES", DEFAULT_LOCK_PROCESSES).split(",") if p.strip()
            ),
            audio_backend=backend,
            sink=name_of("AUDIO_SINK", "watch_sink", NAME_RE),
            source=name_of("AUDIO_SOURCE", "watch_mic", NAME_RE),
            scrcpy_args=tuple(shlex.split(get("SCRCPY_ARGS", DEFAULT_SCRCPY_ARGS))),
            adb_serial=name_of("ADB_SERIAL", "", SERIAL_RE),
            audio_latency_ms=integer("AUDIO_LATENCY_MS", 250, 10, 1000),
            keep_stream_open=get("KEEP_STREAM_OPEN", "0").lower() in ("1", "true", "yes", "on"),
            warmup_ms=integer("WARMUP_MS", 1500, 0, 10_000),
            scrcpy_startup_s=integer("SCRCPY_STARTUP_S", 8, 1, 60),
            capture_match=tuple(
                m.lower() for m in get("CAPTURE_MATCH", "orca").split(",") if m.strip()
            ),
            shortcuts=shortcuts,
            log_level=level,
        )
        if problems:
            raise ConfigError("\n".join(f"  - {p}" for p in problems))
        return cfg
