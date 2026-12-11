import asyncio
import json
import unittest

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from orcachi.agents import AgentWatcher, Snapshot, agent_mood, order_sessions, parse_agents, pick_focus
from orcachi.audio import WatchStream, match_capture, pick_sink_input
from orcachi.config import Config, ConfigError, Shortcut
from orcachi.orca import has_window, wtype_args
from orcachi.server import build_app, compute_mood, peer_allowed, token_ok
from orcachi.state import Dictation

TOKEN = "t" * 40
BASE_ENV = {"ORCACHI_TOKEN": TOKEN, "ORCACHI_ALLOW_FROM": "127.0.0.1/32"}


def load(**overrides: str) -> Config:
    return Config.load({**BASE_ENV, **overrides})


class ConfigTests(unittest.TestCase):
    def test_defaults(self) -> None:
        cfg = Config.load({"ORCACHI_TOKEN": TOKEN})
        self.assertEqual(cfg.port, 8765)
        self.assertEqual([str(n) for n in cfg.allow_from], ["100.64.0.0/10"])
        self.assertEqual(cfg.shortcuts["dictation"], Shortcut(("ctrl",), "e"))
        self.assertNotIn("dictation", cfg.action_names)

    def test_short_token_rejected(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            Config.load({"ORCACHI_TOKEN": "corto"})
        self.assertIn("ORCACHI_TOKEN", str(ctx.exception))

    def test_lan_requires_allow_from(self) -> None:
        with self.assertRaises(ConfigError):
            Config.load({"ORCACHI_TOKEN": TOKEN, "ORCACHI_NETWORK_MODE": "lan"})

    def test_never_binds_all_interfaces(self) -> None:
        for host in ("0.0.0.0", "::"):
            with self.assertRaises(ConfigError):
                load(ORCACHI_BIND_HOSTS=host)

    def test_shortcut_override_and_validation(self) -> None:
        cfg = load(ORCACHI_SHORTCUT_DICTATION="ctrl+alt+F9")
        self.assertEqual(cfg.shortcuts["dictation"], Shortcut(("ctrl", "alt"), "F9"))
        for bad in ("ctrl+;", "hyper+e", "ctrl+", ""):
            with self.assertRaises(ConfigError, msg=bad):
                load(ORCACHI_SHORTCUT_TAB_NEXT=bad)

    def test_all_problems_reported_together(self) -> None:
        with self.assertRaises(ConfigError) as ctx:
            Config.load({"ORCACHI_PORT": "x", "ORCACHI_NETWORK_MODE": "wifi"})
        text = str(ctx.exception)
        for name in ("TOKEN", "PORT", "NETWORK_MODE"):
            self.assertIn(name, text)


class PureLogicTests(unittest.TestCase):
    def test_wtype_args_release_in_reverse(self) -> None:
        sc = Shortcut(("ctrl", "shift"), "bracketright")
        self.assertEqual(
            wtype_args(sc),
            ["-M", "ctrl", "-M", "shift", "-k", "bracketright", "-m", "shift", "-m", "ctrl"],
        )

    def test_has_window_nested_and_xwayland(self) -> None:
        tree = {"nodes": [{"nodes": [], "floating_nodes": [{"app_id": "orca"}]}]}
        self.assertTrue(has_window(tree, "orca"))
        self.assertTrue(has_window({"window_properties": {"class": "Orca"}}, "orca"))
        self.assertFalse(has_window({"nodes": [{"app_id": "foot"}]}, "orca"))

    def test_pick_sink_input_prefers_pid(self) -> None:
        items = [
            {"index": 1, "properties": {"application.name": "scrcpy"}},
            {"index": 2, "properties": {"application.process.id": "42"}},
        ]
        self.assertEqual(pick_sink_input(items, 42)["index"], 2)
        self.assertEqual(pick_sink_input(items, 99)["index"], 1)
        self.assertIsNone(pick_sink_input([], 1))

    def test_match_capture(self) -> None:
        outs = [
            {"index": 1, "source": 7, "properties": {"application.process.binary": "orca-ide"}},
            {"index": 2, "source": 7, "properties": {"application.name": "pw-cat"}},
            {"index": 3, "source": 8, "properties": {"application.process.binary": "orca-ide"}},
        ]
        self.assertEqual([o["index"] for o in match_capture(outs, 7, ("orca",))], [1])

    def test_mood_priorities(self) -> None:
        self.assertEqual(compute_mood(False, False, "recording"), "sleeping")
        self.assertEqual(compute_mood(True, True, "idle"), "sleeping")
        self.assertEqual(compute_mood(True, False, "recording"), "listening")
        self.assertEqual(compute_mood(True, False, "stopping"), "thinking")
        self.assertEqual(compute_mood(True, False, "starting"), "idle")
        self.assertEqual(compute_mood(True, False, "idle"), "idle")

    def test_peer_and_token(self) -> None:
        cfg = Config.load({"ORCACHI_TOKEN": TOKEN})
        self.assertTrue(peer_allowed("100.64.0.2", cfg))
        self.assertTrue(peer_allowed("::ffff:100.64.0.2", cfg))
        self.assertFalse(peer_allowed("192.168.1.5", cfg))
        self.assertFalse(peer_allowed("", cfg))
        self.assertTrue(token_ok(f"Bearer {TOKEN}", TOKEN))
        self.assertFalse(token_ok(f"Bearer {TOKEN}x", TOKEN))
        self.assertFalse(token_ok(TOKEN, TOKEN))
        self.assertFalse(token_ok("", TOKEN))


class FakeAudio:
    def __init__(self) -> None:
        self.capturing = False
        self.running = False
        self.fail: str | None = None

    async def ensure_running(self) -> None:
        if self.fail:
            from orcachi.audio import audio_unavailable

            raise audio_unavailable(self.fail)
        self.running = True

    async def capture_streams(self) -> list[dict]:
        return [{"index": 1}] if self.capturing else []

    async def stop(self) -> None:
        self.running = False


class FakeOrca:
    def __init__(self, audio: FakeAudio, cfg: Config) -> None:
        self.audio, self.cfg = audio, cfg
        self.running = True
        self.locked = False
        self.sent: list[Shortcut] = []
        self.dictation_works = True

    async def is_running(self) -> bool:
        return self.running

    async def is_locked(self) -> bool:
        return self.locked

    async def focus_and_send(self, shortcut: Shortcut) -> None:
        self.sent.append(shortcut)
        if shortcut == self.cfg.shortcuts["cancel"]:
            self.audio.capturing = False
        elif shortcut == self.cfg.shortcuts["dictation"] and self.dictation_works:
            self.audio.capturing = not self.audio.capturing


class ApiBase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        import orcachi.state as state_mod

        state_mod.START_CONFIRM_S = 0.3
        state_mod.STOP_RELEASE_S = 0.3
        self.cfg = load()
        self.audio = FakeAudio()
        self.orca = FakeOrca(self.audio, self.cfg)
        self.dictation = Dictation(self.cfg, self.orca, self.audio)  # type: ignore[arg-type]
        app = build_app(self.cfg, self.orca, self.audio, self.dictation)  # type: ignore[arg-type]
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.auth = {"Authorization": f"Bearer {TOKEN}"}

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def post(self, path: str, **kw):
        return await self.client.post(path, headers=self.auth, **kw)



class ApiTests(ApiBase):
    async def test_auth_required(self) -> None:
        self.assertEqual((await self.client.get("/status")).status, 401)
        bad = await self.client.get("/status", headers={"Authorization": "Bearer nope"})
        self.assertEqual(bad.status, 401)
        self.assertEqual((await self.client.get("/nada", headers=self.auth)).status, 404)

    async def test_source_not_allowed(self) -> None:
        cfg = Config.load({"ORCACHI_TOKEN": TOKEN, "ORCACHI_ALLOW_FROM": "10.9.9.9/32"})
        app = build_app(cfg, self.orca, self.audio, self.dictation)  # type: ignore[arg-type]
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/status", headers=self.auth)
            self.assertEqual(resp.status, 403)

    async def test_toggle_cycle(self) -> None:
        resp = await self.post("/toggle")
        self.assertEqual((await resp.json())["dictation"], "recording")
        self.assertTrue(self.audio.running)
        resp = await self.post("/toggle")
        self.assertEqual((await resp.json())["dictation"], "idle")
        self.assertFalse(self.audio.running)
        self.assertEqual(len(self.orca.sent), 2)

    async def test_start_and_stop_are_idempotent(self) -> None:
        await self.post("/start")
        await self.post("/start")
        self.assertEqual(len(self.orca.sent), 1)
        await self.post("/stop")
        await self.post("/stop")
        self.assertEqual(len(self.orca.sent), 2)

    async def test_orca_closed(self) -> None:
        self.orca.running = False
        resp = await self.post("/start")
        self.assertEqual(resp.status, 409)
        self.assertEqual((await resp.json())["error"], "orca_closed")
        self.assertEqual(self.dictation.state, "idle")

    async def test_screen_locked_blocks_dictation_and_actions(self) -> None:
        self.orca.locked = True
        resp = await self.post("/start")
        self.assertEqual(resp.status, 409)
        self.assertEqual((await resp.json())["error"], "screen_locked")
        resp = await self.post("/action", json={"action": "tab.next"})
        self.assertEqual((await resp.json())["error"], "screen_locked")
        self.assertEqual(self.orca.sent, [])
        self.assertFalse(self.audio.running)
        body = await (await self.client.get("/status", headers=self.auth)).json()
        self.assertTrue(body["screen_locked"])

    async def test_cancel_discards_an_active_dictation(self) -> None:
        await self.post("/start")
        resp = await self.post("/cancel")
        self.assertEqual((await resp.json())["dictation"], "idle")
        self.assertEqual(self.orca.sent[-1], self.cfg.shortcuts["cancel"])
        self.assertEqual(len(self.orca.sent), 2)
        self.assertFalse(self.audio.capturing)
        self.assertFalse(self.audio.running)

    async def test_cancel_without_capture_never_sends_escape(self) -> None:
        """Sin dictado, un Escape llega a la terminal e interrumpe al agente: no se debe mandar."""
        resp = await self.post("/cancel")
        self.assertEqual(resp.status, 200)
        self.assertEqual(self.orca.sent, [])

    async def test_cancel_is_not_a_navigation_action(self) -> None:
        self.assertNotIn("cancel", self.cfg.action_names)
        self.assertNotIn("dictation", self.cfg.action_names)
        for name in ("cancel", "dictation"):
            resp = await self.post("/action", json={"action": name})
            self.assertEqual((await resp.json())["error"], "unknown_action", name)
        self.assertEqual(self.orca.sent, [])

    async def test_audio_unavailable_leaves_idle(self) -> None:
        self.audio.fail = "sin reloj"
        resp = await self.post("/start")
        self.assertEqual(resp.status, 503)
        self.assertEqual((await resp.json())["error"], "audio_unavailable")
        self.assertEqual(self.dictation.state, "idle")
        self.assertEqual(self.orca.sent, [])

    async def test_no_capture_is_reported_and_cleaned_up(self) -> None:
        self.orca.dictation_works = False
        resp = await self.post("/start")
        self.assertEqual(resp.status, 504)
        self.assertEqual((await resp.json())["error"], "no_capture")
        self.assertEqual(self.dictation.state, "idle")
        self.assertFalse(self.audio.running)

    async def test_stop_does_not_resend_shortcut_if_orca_already_stopped(self) -> None:
        await self.post("/start")
        self.audio.capturing = False
        await self.post("/stop")
        self.assertEqual(len(self.orca.sent), 1)
        self.assertEqual(self.dictation.state, "idle")

    async def test_status_reconciles_keyboard_dictation(self) -> None:
        self.audio.capturing = True
        body = await (await self.client.get("/status", headers=self.auth)).json()
        self.assertTrue(body["orca_capturing"])
        self.assertEqual(body["dictation"], "recording")
        self.assertEqual(body["mood"], "listening")

    async def test_action_whitelist_and_rate_limit(self) -> None:
        resp = await self.post("/action", json={"action": "tab.next"})
        self.assertEqual(resp.status, 200)
        self.assertEqual(self.orca.sent[-1], self.cfg.shortcuts["tab.next"])
        again = await self.post("/action", json={"action": "tab.next"})
        self.assertEqual(again.status, 429)
        for bad in ({"action": "dictation"}, {"action": "rm -rf"}, {"action": 3}):
            resp = await self.post("/action", json=bad)
            self.assertEqual((await resp.json())["error"], "unknown_action", bad)
        resp = await self.post("/action", data="no es json")
        self.assertEqual((await resp.json())["error"], "bad_request")


class FakeStream(WatchStream):
    """WatchStream sin pw-cat: guarda lo recibido y simula la captura de Orca."""

    def __init__(self, cfg: Config) -> None:
        super().__init__(cfg)
        self.capturing = False
        self.is_open = False
        self.flushed = False
        self.fed: list[bytes] = []

    @property
    def running(self) -> bool:
        return self.is_open

    async def open(self) -> None:
        if self.is_open:
            from orcachi.errors import OrcachiError

            raise OrcachiError("busy", 409)
        self.is_open = True

    async def feed(self, chunk: bytes) -> None:
        self.fed.append(chunk)

    async def ensure_running(self) -> None:
        pass

    async def flush(self) -> None:
        self.flushed = True

    async def capture_streams(self) -> list[dict]:
        return [{"index": 1}] if self.capturing else []

    async def stop(self) -> None:
        self.is_open = False


class WsOrca(FakeOrca):
    async def focus_and_send(self, shortcut: Shortcut) -> None:
        self.sent.append(shortcut)
        if shortcut == self.cfg.shortcuts["cancel"]:
            self.audio.capturing = False
        elif shortcut == self.cfg.shortcuts["dictation"]:
            self.audio.capturing = not self.audio.capturing


HELLO = {"type": "hello", "format": "s16le", "rate": 16000, "channels": 1}
FRAME = b"\x01\x00" * 320


class WsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        import orcachi.state as state_mod

        state_mod.START_CONFIRM_S = 0.3
        state_mod.STOP_RELEASE_S = 0.3
        self.cfg = load(ORCACHI_AUDIO_BACKEND="websocket")
        self.stream = FakeStream(self.cfg)
        self.orca = WsOrca(self.stream, self.cfg)  # type: ignore[arg-type]
        self.dictation = Dictation(self.cfg, self.orca, self.stream)  # type: ignore[arg-type]
        app = build_app(self.cfg, self.orca, self.stream, self.dictation)  # type: ignore[arg-type]
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.auth = {"Authorization": f"Bearer {TOKEN}"}

    async def asyncTearDown(self) -> None:
        await self.client.close()

    async def connect(self):
        return await self.client.ws_connect("/audio", headers=self.auth)

    async def settle(self) -> None:
        for _ in range(50):
            await asyncio.sleep(0.02)
            if not self.stream.is_open:
                return

    async def test_full_session(self) -> None:
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_bytes(FRAME)
        self.assertEqual((await ws.receive_json())["state"], "recording")
        await ws.send_bytes(FRAME)
        await ws.send_json({"type": "stop"})
        self.assertEqual((await ws.receive_json())["state"], "idle")
        self.assertEqual((await ws.receive()).type, WSMsgType.CLOSE)
        self.assertEqual(len(self.stream.fed), 2)
        self.assertTrue(self.stream.flushed)
        self.assertEqual(len(self.orca.sent), 2)
        self.assertEqual(self.dictation.state, "idle")
        self.assertFalse(self.stream.is_open)

    async def test_mic_mode_streams_without_touching_orca(self) -> None:
        ws = await self.connect()
        await ws.send_json({**HELLO, "mode": "mic"})
        self.assertEqual((await ws.receive_json())["state"], "recording")
        await ws.send_bytes(FRAME)
        await ws.send_json({"type": "stop"})
        self.assertEqual((await ws.receive_json())["state"], "idle")
        self.assertEqual(len(self.stream.fed), 1)
        self.assertEqual(self.orca.sent, [], "ningún atajo hacia Orca")
        self.assertEqual(self.dictation.state, "idle")
        await self.settle()
        self.assertFalse(self.stream.is_open)

    async def test_unknown_mode_is_rejected(self) -> None:
        ws = await self.connect()
        await ws.send_json({**HELLO, "mode": "radio"})
        msg = await ws.receive_json()
        self.assertEqual((msg["type"], msg["code"]), ("error", "bad_hello"))

    async def test_bad_hello_is_rejected(self) -> None:
        ws = await self.connect()
        await ws.send_json({"type": "hello", "format": "f32", "rate": 48000, "channels": 2})
        msg = await ws.receive_json()
        self.assertEqual((msg["type"], msg["code"]), ("error", "bad_hello"))
        self.assertEqual(self.orca.sent, [])

    async def test_odd_frame_is_rejected(self) -> None:
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_bytes(b"\x00\x00\x00")
        self.assertEqual((await ws.receive_json())["code"], "bad_frame")
        self.assertEqual(self.orca.sent, [])

    async def test_disconnect_while_recording_stops_dictation(self) -> None:
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_bytes(FRAME)
        self.assertEqual((await ws.receive_json())["state"], "recording")
        await ws.close()
        await self.settle()
        self.assertEqual(len(self.orca.sent), 2)
        self.assertEqual(self.dictation.state, "idle")
        self.assertFalse(self.stream.capturing)

    async def test_orca_closed_is_reported_over_the_socket(self) -> None:
        self.orca.running = False
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_bytes(FRAME)
        msg = await ws.receive_json()
        self.assertEqual((msg["type"], msg["code"]), ("error", "orca_closed"))
        self.assertEqual((await ws.receive()).type, WSMsgType.CLOSE)

    async def test_screen_locked_is_reported_over_the_socket(self) -> None:
        self.orca.locked = True
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_bytes(FRAME)
        await ws.send_bytes(FRAME)
        await ws.send_bytes(FRAME)
        first = await ws.receive_json()
        self.assertEqual((first["type"], first["code"]), ("error", "screen_locked"))
        self.assertEqual(self.orca.sent, [])

    async def test_cancel_over_the_socket_discards_without_flushing(self) -> None:
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_bytes(FRAME)
        self.assertEqual((await ws.receive_json())["state"], "recording")
        await ws.send_json({"type": "cancel"})
        self.assertEqual((await ws.receive_json())["state"], "idle")
        self.assertEqual(self.orca.sent[-1], self.cfg.shortcuts["cancel"])
        self.assertFalse(self.stream.flushed)
        self.assertFalse(self.stream.capturing)
        self.assertEqual((await ws.receive()).type, WSMsgType.CLOSE)
        self.assertEqual(self.dictation.state, "idle")

    async def test_cancel_before_orca_captures_sends_no_escape(self) -> None:
        self.orca.dictation_works = False
        ws = await self.connect()
        await ws.send_json(HELLO)
        await ws.send_json({"type": "cancel"})
        await ws.receive_json()
        self.assertEqual(self.orca.sent, [])

    async def test_second_session_is_busy(self) -> None:
        first = await self.connect()
        await first.send_json(HELLO)
        await first.send_bytes(FRAME)
        await first.receive_json()
        resp = await self.client.get("/audio", headers=self.auth)
        self.assertEqual(resp.status, 409)
        await first.close()

    async def test_requires_token(self) -> None:
        resp = await self.client.get("/audio")
        self.assertEqual(resp.status, 401)

    async def test_wrong_backend(self) -> None:
        cfg = load()
        audio = FakeAudio()
        app = build_app(cfg, FakeOrca(audio, cfg), audio, Dictation(cfg, FakeOrca(audio, cfg), audio))  # type: ignore[arg-type]
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/audio", headers=self.auth)
            self.assertEqual(resp.status, 503)


class PlaybackBacklogTests(unittest.IsolatedAsyncioTestCase):
    async def test_flush_waits_for_burst_to_finish_playing(self) -> None:
        import orcachi.audio as audio_mod

        stream = WatchStream(load(ORCACHI_AUDIO_BACKEND="websocket"))

        class Pipe:
            def write(self, data: bytes) -> None:
                pass

            async def drain(self) -> None:
                pass

        class Proc:
            returncode = None
            stdin = Pipe()

        stream._pw = Proc()  # type: ignore[assignment]
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        await stream.feed(b"\x00" * int(audio_mod.BYTES_PER_S * 0.6))
        self.assertAlmostEqual(stream._play_end - t0, 0.6, delta=0.05)
        await stream.feed(b"\x00" * int(audio_mod.BYTES_PER_S * 0.4))
        self.assertAlmostEqual(stream._play_end - t0, 1.0, delta=0.05)
        await stream.flush()
        self.assertGreaterEqual(loop.time() - t0, 1.0)


def row(sid: str, state: str, repo: str = "orcachi", title: str | None = "chat", updated: int = 1_000_000, **extra) -> dict:
    return {
        "orcaSessionId": sid, "kind": "terminal", "agent": "claude", "state": state, "repo": repo,
        "workspace": "main", "title": title, "lastAssistantMessage": "secreto", "updatedAt": updated, **extra,
    }


def listing(*rows: dict) -> dict:
    return {"id": "x", "ok": True, "result": {"agents": list(rows), "truncated": False}}


class AgentLogicTests(unittest.TestCase):
    def test_parse_real_shape_and_skip_malformed(self) -> None:
        payload = listing(row("a", "working"), {"state": "done"}, "basura", row("b", "done", title=None))
        agents = parse_agents(payload, "local")
        self.assertEqual([a.session_id for a in agents], ["a", "b"])
        self.assertIsNone(agents[1].title)
        self.assertEqual(parse_agents({"ok": False, "error": {"code": "x"}}, "local"), [])
        self.assertEqual(parse_agents(None, "local"), [])

    def test_public_view_hides_the_last_message(self) -> None:
        agent = parse_agents(listing(row("a", "working")), "local")[0]
        self.assertNotIn("lastAssistantMessage", agent.public())
        self.assertNotIn("secreto", json.dumps(agent.public()))

    def test_focus_priority(self) -> None:
        now = 10_000_000
        agents = parse_agents(
            listing(
                row("done-new", "done", updated=now - 1_000),
                row("work", "working", updated=now - 5_000),
                row("wait-old", "waiting", updated=now - 9_000),
                row("block", "blocked", updated=now - 2_000),
            ),
            "local",
        )
        self.assertEqual(pick_focus(agents, now, 30).session_id, "block")
        self.assertEqual(pick_focus([a for a in agents if a.state != "blocked"], now, 30).session_id, "wait-old")
        self.assertEqual(pick_focus([a for a in agents if a.state in ("working", "done")], now, 30).session_id, "work")
        done_only = [a for a in agents if a.state == "done"]
        self.assertEqual(pick_focus(done_only, now, 30).session_id, "done-new")
        self.assertIsNone(pick_focus(done_only, now + 31 * 60_000, 30), "un chat viejo no se muestra")

    def test_mood_priority(self) -> None:
        work, wait, done = (parse_agents(listing(row("a", st)), "l")[0] for st in ("working", "waiting", "done"))
        self.assertEqual(agent_mood(work, False), "working")
        self.assertEqual(agent_mood(work, True), "celebrating")
        self.assertEqual(agent_mood(wait, True), "waiting")
        self.assertIsNone(agent_mood(done, False))
        self.assertIsNone(agent_mood(None, False))


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class AgentWatcherTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.calls: list[tuple] = []
        self.answers: dict[str, tuple[int, str, str]] = {}

    async def runner(self, *argv: str, timeout: float = 5.0):
        self.calls.append(argv)
        key = argv[argv.index("--environment") + 1] if "--environment" in argv else "local"
        return self.answers.get(key, (1, "", "sin respuesta"))

    def watcher(self, **env: str) -> AgentWatcher:
        return AgentWatcher(load(**env), runner=self.runner, clock=self.clock, wall=lambda: 1_000.0)

    def answer(self, key: str, *rows: dict) -> None:
        self.answers[key] = (0, json.dumps(listing(*rows)), "")

    async def test_cache_avoids_extra_queries(self) -> None:
        self.answer("local", row("a", "working", updated=999_000))
        w = self.watcher(ORCACHI_AGENTS_POLL_SECONDS="8")
        first = await w.snapshot()
        await w.snapshot()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(first.mood, "working")
        self.clock.now += 9
        await w.snapshot()
        self.assertEqual(len(self.calls), 2)

    async def test_inactive_and_disabled_do_not_query(self) -> None:
        self.answer("local", row("a", "working"))
        self.assertEqual(await self.watcher().snapshot(active=False), Snapshot())
        self.assertEqual(await self.watcher(ORCACHI_AGENTS_POLL_SECONDS="0").snapshot(), Snapshot())
        self.assertEqual(self.calls, [])

    async def test_celebrates_when_working_turns_done(self) -> None:
        w = self.watcher()
        self.answer("local", row("a", "working"))
        self.assertEqual((await w.snapshot()).mood, "working")
        self.clock.now += 9
        self.answer("local", row("a", "done"))
        self.assertEqual((await w.snapshot()).mood, "celebrating")
        self.clock.now += 3
        self.assertEqual((await w.snapshot()).mood, "celebrating")
        self.clock.now += 3
        self.assertIsNone((await w.snapshot()).mood, "la celebración dura unos segundos")

    async def test_mood_follows_the_selected_chat_not_the_busiest_one(self) -> None:
        w = self.watcher()
        self.answer("local", row("busy", "working"), row("quiet", "done"))
        await w.snapshot()
        self.assertEqual((await w.snapshot()).mood, "working")
        w.select("quiet")
        snap = await w.snapshot()
        self.assertEqual(snap.focus.session_id, "quiet")
        self.assertIsNone(snap.mood, "el chat elegido ya terminó: la cara no trabaja")

    async def test_no_celebration_after_a_long_gap(self) -> None:
        w = self.watcher()
        self.answer("local", row("a", "working"))
        await w.snapshot()
        self.clock.now += 3600
        self.answer("local", row("a", "done"))
        self.assertIsNone((await w.snapshot()).mood)

    async def test_unreachable_environment_does_not_hide_local_agents(self) -> None:
        self.answer("local", row("a", "waiting"))
        self.answers["vm"] = (1, "", "Could not connect to the remote Orca runtime.")
        w = self.watcher(ORCACHI_ORCA_ENVIRONMENTS="vm")
        snap = await w.snapshot()
        self.assertEqual(snap.mood, "waiting")
        self.assertEqual([a.host for a in snap.agents], ["local"])
        self.assertTrue(any("--environment" in c and "vm" in c for c in self.calls))

    async def test_a_slow_environment_does_not_delay_the_snapshot(self) -> None:
        import orcachi.agents as agents_mod

        self.answer("local", row("a", "working"))
        self.answer("vm", row("r", "done"))
        base = self.runner

        async def slow_vm(*argv: str, timeout: float = 5.0):
            if "--environment" in argv:
                await asyncio.sleep(3)
            return await base(*argv, timeout=timeout)

        old, agents_mod.SNAPSHOT_WAIT_S = agents_mod.SNAPSHOT_WAIT_S, 0.2
        try:
            w = AgentWatcher(load(ORCACHI_ORCA_ENVIRONMENTS="vm"), runner=slow_vm, clock=self.clock, wall=lambda: 1_000.0)
            started = asyncio.get_running_loop().time()
            snap = await w.snapshot()
            self.assertLess(asyncio.get_running_loop().time() - started, 1.0, "no espera a la VM lenta")
            self.assertEqual([a.host for a in snap.agents], ["local"])
            await asyncio.sleep(3.2)
            self.assertEqual(sorted(a.host for a in (await w.snapshot()).agents), ["local", "vm"], "la VM aparece cuando responde")
        finally:
            agents_mod.SNAPSHOT_WAIT_S = old

    async def test_environment_agents_are_tagged_with_their_host(self) -> None:
        self.answer("local")
        self.answer("vm", row("r", "working"))
        snap = await self.watcher(ORCACHI_ORCA_ENVIRONMENTS="vm").snapshot()
        self.assertEqual(snap.focus.host, "vm")


class StatusAgentsTests(ApiBase):
    async def test_status_reports_focus_and_mood(self) -> None:
        w = AgentWatcher(self.cfg, runner=_static_runner(listing(row("a", "waiting", repo="proj", title="refactor"))))
        app = build_app(self.cfg, self.orca, self.audio, self.dictation, w)  # type: ignore[arg-type]
        async with TestClient(TestServer(app)) as client:
            body = await (await client.get("/status", headers=self.auth)).json()
        self.assertEqual(body["mood"], "waiting")
        self.assertEqual(body["focus"]["repo"], "proj")
        self.assertEqual(body["focus"]["title"], "refactor")
        self.assertEqual(body["agents"]["attention"], 1)
        self.assertNotIn("secreto", json.dumps(body))

    async def test_listening_wins_over_agents(self) -> None:
        w = AgentWatcher(self.cfg, runner=_static_runner(listing(row("a", "waiting"))))
        app = build_app(self.cfg, self.orca, self.audio, self.dictation, w)  # type: ignore[arg-type]
        self.audio.capturing = True
        async with TestClient(TestServer(app)) as client:
            body = await (await client.get("/status", headers=self.auth)).json()
        self.assertEqual(body["mood"], "listening")

    async def test_events_pushes_on_connect_and_only_on_change(self) -> None:
        rows = [row("a", "working", repo="proj")]
        w = AgentWatcher(self.cfg, runner=lambda *a, **k: _static_runner(listing(*rows))(*a, **k))
        app = build_app(self.cfg, self.orca, self.audio, self.dictation, w)  # type: ignore[arg-type]
        async with TestClient(TestServer(app)) as client:
            ws = await client.ws_connect("/events", headers=self.auth)
            first = await ws.receive_json(timeout=3)
            self.assertEqual((first["type"], first["mood"]), ("status", "working"))
            with self.assertRaises(asyncio.TimeoutError):
                await ws.receive_json(timeout=1.5)
            rows[0] = row("a", "waiting", repo="proj")
            w._fetched_at = None
            pushed = await ws.receive_json(timeout=3)
            self.assertEqual(pushed["mood"], "waiting")
            await ws.close()

    async def test_events_needs_the_token(self) -> None:
        app = build_app(self.cfg, self.orca, self.audio, self.dictation, AgentWatcher(self.cfg))  # type: ignore[arg-type]
        async with TestClient(TestServer(app)) as client:
            resp = await client.get("/events")
            self.assertEqual(resp.status, 401)


def routed_runner(rows: list[dict], terminals: list[dict] | None = None, calls: list | None = None, switch_rc: int = 0):
    """Una CLI de Orca falsa que distingue agent list, terminal list y terminal switch."""

    async def runner(*argv: str, timeout: float = 5.0):
        if calls is not None:
            calls.append(argv)
        if argv[1:3] == ("agent", "list"):
            return 0, json.dumps(listing(*rows)), ""
        if argv[1:3] == ("terminal", "list"):
            return 0, json.dumps({"ok": True, "result": {"terminals": terminals or []}}), ""
        if argv[1:3] == ("terminal", "switch"):
            return switch_rc, "{}", "" if switch_rc == 0 else "no se pudo"
        return 1, "", "comando desconocido"

    return runner


def terminal(tab: str, leaf: str, handle: str) -> dict:
    return {"tabId": tab, "leafId": leaf, "handle": handle}


class SessionTests(unittest.IsolatedAsyncioTestCase):
    def test_order_is_most_recent_first(self) -> None:
        agents = parse_agents(
            listing(row("old", "done", updated=100), row("new", "working", updated=300), row("mid", "waiting", updated=200)),
            "local",
        )
        self.assertEqual([x.session_id for x in order_sessions(agents)], ["new", "mid", "old"])

    def test_project_adds_the_worktree_unless_it_is_main(self) -> None:
        agents = parse_agents(listing(row("a", "done", repo="r", workspace="dev"), row("b", "done", repo="r", workspace="main")), "local")
        self.assertEqual([a.project for a in agents], ["r/dev", "r"])

    async def test_selection_overrides_the_automatic_focus_and_expires(self) -> None:
        clock = FakeClock()
        rows = [row("a", "working", updated=900_000), row("b", "done", updated=800_000)]
        w = AgentWatcher(load(), runner=routed_runner(rows), clock=clock, wall=lambda: 1_000.0)
        self.assertEqual((await w.snapshot()).focus.session_id, "a")
        w.select("b")
        self.assertEqual((await w.snapshot()).focus.session_id, "b")
        clock.now += 301
        self.assertEqual((await w.snapshot()).focus.session_id, "a", "la elección vence y vuelve la automática")

    async def test_selection_is_dropped_when_the_session_disappears(self) -> None:
        clock = FakeClock()
        calls: list = []
        rows = [row("a", "working", updated=900_000), row("b", "done", updated=800_000)]
        w = AgentWatcher(load(), runner=routed_runner(rows, calls=calls), clock=clock, wall=lambda: 1_000.0)
        await w.snapshot()
        w.select("b")
        rows.pop(1)
        clock.now += 9
        self.assertEqual((await w.snapshot()).focus.session_id, "a")

    async def test_select_unknown_session(self) -> None:
        w = AgentWatcher(load(), runner=routed_runner([row("a", "done")]), clock=FakeClock(), wall=lambda: 1.0)
        await w.snapshot()
        from orcachi.errors import OrcachiError

        with self.assertRaises(OrcachiError) as ctx:
            w.select("nope")
        self.assertEqual(ctx.exception.code, "session_not_found")

    async def test_switch_maps_pane_key_to_the_terminal_handle(self) -> None:
        calls: list = []
        rows = [row("a", "done", paneKey="tab1:leaf1"), row("b", "done", paneKey="tab2:leaf2")]
        terms = [terminal("tab1", "leaf1", "term_one"), terminal("tab2", "leaf2", "term_two")]
        w = AgentWatcher(load(), runner=routed_runner(rows, terms, calls), clock=FakeClock(), wall=lambda: 1.0)
        await w.snapshot()
        await w.switch(w.select("b"))
        switch = [c for c in calls if c[1:3] == ("terminal", "switch")]
        self.assertEqual(switch[0][3:5], ("--terminal", "term_two"))

    async def test_switch_reuses_the_terminal_list_and_retries_when_it_is_stale(self) -> None:
        rows = [row("a", "done", paneKey="tab1:leaf1")]
        calls: list = []
        w = AgentWatcher(load(), runner=routed_runner(rows, [terminal("tab1", "leaf1", "h1")], calls=calls))
        await w.snapshot()
        await w.switch(w.select("a"))
        await w.switch(w.select("a"))
        lists = [c for c in calls if c[1:3] == ("terminal", "list")]
        self.assertEqual(len(lists), 1, "la segunda vez no vuelve a listar las terminales")

    async def test_switch_failures_are_reported(self) -> None:
        from orcachi.errors import OrcachiError

        rows = [row("a", "done", paneKey="tab1:leaf1"), row("c", "done", kind="chat", paneKey="x:y")]
        w = AgentWatcher(load(), runner=routed_runner(rows, []), clock=FakeClock(), wall=lambda: 1.0)
        await w.snapshot()
        with self.assertRaises(OrcachiError) as gone:
            await w.switch(w.select("a"))
        self.assertEqual(gone.exception.code, "session_not_found")
        with self.assertRaises(OrcachiError) as unsupported:
            await w.switch(w.select("c"))
        self.assertEqual(unsupported.exception.code, "switch_unsupported")
        failing = AgentWatcher(
            load(), runner=routed_runner(rows[:1], [terminal("tab1", "leaf1", "t")], switch_rc=1),
            clock=FakeClock(), wall=lambda: 1.0,
        )
        await failing.snapshot()
        with self.assertRaises(OrcachiError) as failed:
            await failing.switch(failing.select("a"))
        self.assertEqual(failed.exception.code, "switch_failed")


class FocusApiTests(ApiBase):
    def build(self, rows, terms, calls=None):
        watcher = AgentWatcher(self.cfg, runner=routed_runner(rows, terms, calls))
        return build_app(self.cfg, self.orca, self.audio, self.dictation, watcher)  # type: ignore[arg-type]

    async def test_focus_switches_and_status_follows(self) -> None:
        calls: list = []
        rows = [row("a", "working", repo="r1", paneKey="t1:l1"), row("b", "done", repo="r2", paneKey="t2:l2")]
        terms = [terminal("t1", "l1", "h1"), terminal("t2", "l2", "h2")]
        async with TestClient(TestServer(self.build(rows, terms, calls))) as client:
            status = await (await client.get("/status", headers=self.auth)).json()
            self.assertEqual([s["id"] for s in status["sessions"]], ["a", "b"])
            self.assertEqual(status["focus"]["id"], "a")
            resp = await client.post("/focus", headers=self.auth, json={"session": "b"})
            self.assertEqual(resp.status, 200)
            self.assertEqual((await resp.json())["focus"]["project"], "r2")
            after = await (await client.get("/status", headers=self.auth)).json()
            self.assertEqual(after["focus"]["id"], "b")
        self.assertTrue(any(c[1:3] == ("terminal", "switch") and c[4] == "h2" for c in calls))

    async def test_focus_errors(self) -> None:
        rows = [row("a", "done", paneKey="t1:l1")]
        terms = [terminal("t1", "l1", "h1")]
        app = self.build(rows, terms)
        from orcachi.server import THROTTLE_FOCUS

        app[THROTTLE_FOCUS].interval = 0
        async with TestClient(TestServer(app)) as client:
            bad = await client.post("/focus", headers=self.auth, data="no es json")
            self.assertEqual((await bad.json())["error"], "bad_request")
            missing = await client.post("/focus", headers=self.auth, json={"session": "zzz"})
            self.assertEqual(missing.status, 404)
            self.assertEqual((await missing.json())["error"], "session_not_found")
            self.orca.locked = True
            locked = await client.post("/focus", headers=self.auth, json={"session": "a"})
            self.assertEqual((await locked.json())["error"], "screen_locked")

    async def test_focus_is_rate_limited(self) -> None:
        rows = [row("a", "done", paneKey="t1:l1")]
        terms = [terminal("t1", "l1", "h1")]
        async with TestClient(TestServer(self.build(rows, terms))) as client:
            first = await client.post("/focus", headers=self.auth, json={"session": "a"})
            second = await client.post("/focus", headers=self.auth, json={"session": "a"})
            self.assertEqual(first.status, 200)
            self.assertEqual(second.status, 429)


def _static_runner(payload: dict):
    async def runner(*argv: str, timeout: float = 5.0):
        return 0, json.dumps(payload), ""

    return runner


if __name__ == "__main__":
    unittest.main()
