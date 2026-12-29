"""Exercise model selection and launch safety with fake engines and temporary presets."""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "switcher"), str(ROOT)]
import switcher as S

C, P = S.C, S.P
STRATA = {"id": "qwen4-35b-a3b-compact", "family": "qwen4-35b-a3b", "kind": "launch", "model": "compact",
          "contexts": ["32k", "256k"], "data_dir": "F:/Strata/models", "label": "Qwen4 Compact"}


class Switcher(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        files = {
            "TERMINAL": self.root, "SERVER": self.root / "server.py", "PYTHON": self.root / "python.exe",
            "READY_FILE": self.root / "ready.json", "PROCESS_FILE": self.root / "process.json",
            "LOG_FILE": self.root / "polystrata.log",
        }
        self.enterContext(patch.multiple(P, **files))
        self.enterContext(patch.multiple(C, LAST_FILE=self.root / "last.json", LOG_FILE=self.root / "switch.log",
                                        state=dict(C.state, busy=False, log=[])))
        for p in (P.SERVER, P.PYTHON, self.root / "strata-poly.exe", self.root / "model.gguf"):
            p.touch()
        self.config = self.root / "strata-qwen4-preset.json"
        self.config.write_text(json.dumps({"exe": str(self.root / "strata-poly.exe"), "model_name": "qwen4-iq4",
                                           "display_name": "Qwen4 IQ4", "cwd": str(self.root),
                                           "args": ["--model", "model.gguf", "--max-context", "262144"]}))
        C.LAST_FILE.write_text(json.dumps({"kind": "launch", "preset": "sw-qwen4-35b-a3b-compact-256k",
                                           "model": STRATA["id"], "context": "256k"}))
        self.strata_preset = C.LAST_FILE.read_bytes()
        self.poly_model = P.installed_models()[0]
        self.enterContext(patch.object(C, "installed_models", return_value=[STRATA]))

    def act(self, action, **body):
        # Execute the same queued job synchronously for deterministic assertions.
        def run(target, args, daemon):
            return Mock(start=lambda: target(*args))
        with patch.object(S.threading, "Thread", side_effect=run):
            return S.start_action(action, body)

    def test_discovers_only_installed_config_and_uses_its_context(self):
        (self.root / "strata-broken.json").write_text("{cut off")
        (self.root / "strata-unrelated.json").write_text("{}")
        self.assertEqual(P.installed_models(), [self.poly_model])
        self.assertEqual(self.poly_model["contexts"], ["256k"])
        (self.root / "model.gguf").unlink()
        self.assertEqual(P.installed_models(), [])

    def test_switches_from_strata_to_polystrata_and_restarts_saved_strata(self):
        order = []
        step = lambda name: lambda *a, **kw: order.append(name) or True
        with patch.multiple(P, available=step("preflight"), stop=step("stop poly"), start=step("start poly")), \
                patch.object(S, "stop_strata_for_poly", side_effect=step("stop strata")):
            self.assertEqual(self.act("switch", engine="polystrata", model=self.poly_model["id"], context="256k")[0], 202)
        self.assertEqual(order, ["preflight", "stop strata", "stop poly", "start poly"])
        self.assertTrue(C.state["ok"])
        self.assertEqual(C.LAST_FILE.read_bytes(), self.strata_preset)
        with patch.object(P, "owned_process", return_value={"pid": 50}), patch.object(P, "stop", side_effect=step("stop poly")), \
                patch.object(C, "run_strata", return_value=True) as launch:
            self.assertEqual(self.act("start")[0], 202)
        self.assertTrue(C.state["ok"])
        self.assertEqual(launch.call_args.args[0], ["launch", "--preset", C.last()["preset"], "--yes", "--no-tui"])

    def test_switching_back_by_model_keeps_saved_options(self):
        with patch.object(P, "owned_process", return_value={"pid": 50}), patch.object(P, "stop", return_value=True), \
                patch.object(C, "stop_serve", return_value=True), patch.object(C, "run_strata", return_value=True) as launch:
            self.assertEqual(self.act("switch", model=STRATA["id"], context="256k")[0], 202)
        self.assertEqual(launch.call_args.args[0], ["launch", "--preset", C.last()["preset"], "--restart", "--yes", "--no-tui"])

    def test_rejects_invalid_or_busy_switch(self):
        with patch.object(S, "stop_strata_for_poly") as stop:
            self.assertEqual(self.act("switch", engine="polystrata", model="../../server", context="256k")[0], 400)
            self.assertEqual(self.act("switch", engine="polystrata", model=self.poly_model["id"], context="32k")[0], 400)
            self.assertEqual(self.act("switch", engine="other", model=self.poly_model["id"], context="256k")[0], 400)
            C.state["busy"] = True
            self.assertEqual(self.act("switch", engine="polystrata", model=self.poly_model["id"], context="256k")[0], 409)
            stop.assert_not_called()

    def test_external_listener_does_not_unload_strata(self):
        with patch.object(C, "port_in_use", return_value=True), patch.object(S, "stop_strata_for_poly") as stop:
            self.assertEqual(self.act("switch", engine="polystrata", model=self.poly_model["id"], context="256k")[0], 202)
            stop.assert_not_called()
        self.assertFalse(C.state["ok"])
        self.assertTrue(any("outside Switcher" in line for line in C.state["log"]))
        self.assertEqual(C.LAST_FILE.read_bytes(), self.strata_preset)

    def test_refuses_to_start_polystrata_until_strata_releases_port(self):
        with patch.object(C, "port_in_use", return_value=False), patch.object(C, "serve_pid", return_value=None), \
                patch.object(C, "fetch_json", return_value={"loaded": True}), patch.object(C, "stop_launch") as stop, \
                patch.object(C, "wait_port_free", return_value=False), patch.object(P, "start") as start:
            self.assertEqual(self.act("switch", engine="polystrata", model=self.poly_model["id"], context="256k")[0], 202)
        stop.assert_called_once()
        start.assert_not_called()
        self.assertFalse(C.state["ok"])

    def test_launch_uses_owned_ready_file_and_loopback_address(self):
        def start(cmd, **kw):
            ready_path = Path(cmd[-1])
            self.assertEqual(cmd[:-1], [str(P.PYTHON), str(P.SERVER), "--engine", "strata", "--config", str(self.config),
                                       "--host", "127.0.0.1", "--port", "8081", "--ready-file"])
            self.assertEqual(ready_path.parent, P.READY_FILE.parent)
            self.assertNotEqual(ready_path, P.READY_FILE)
            self.assertEqual(kw["cwd"], P.TERMINAL)
            # The Windows virtual environment launcher remains the process we stop.
            ready_path.write_text(json.dumps({"pid": 21, "api_url": P.URL,
                                              "model_id": "qwen4-iq4", "model_state": "ready"}))
            return Mock(pid=20, poll=lambda: None)

        with patch.object(C, "port_in_use", return_value=False), patch.object(P, "creation_time", return_value=42), \
                patch.object(P.subprocess, "Popen", side_effect=start), \
                patch.object(P, "health", return_value={"loaded": True, "model": "qwen4-iq4", "max_context": 262144}):
            self.assertTrue(P.start(self.poly_model, Mock()))
            self.assertEqual(P.owned_process()["pid"], 20)
            self.assertEqual(list(self.root.glob("ready-*.json")), [])
        with patch.object(P, "creation_time", return_value=84), patch.object(P.subprocess, "run") as stop:
            self.assertTrue(P.stop(Mock()))
            stop.assert_not_called()

    def test_unready_exit_leaves_no_active_process(self):
        proc = Mock(pid=20, poll=lambda: 5, returncode=5)
        with patch.object(C, "port_in_use", return_value=False), patch.object(P, "creation_time", side_effect=[42, None]), \
                patch.object(P.subprocess, "Popen", return_value=proc), patch.object(P, "health") as health:
            say = Mock()
            self.assertFalse(P.start(self.poly_model, say))
        health.assert_not_called()
        say.assert_any_call("PolyStrata exited with code 5.")

    def test_polystrata_uses_alter_tools_without_changing_model_options(self):
        before = P.read_object(self.config)
        with patch.object(S.TURBO, "wanted_mcp", return_value=({"shell": {"command": "shell-tool"}}, lambda *a: False)):
            S.prepare_poly_tools(self.config)
        after = P.read_object(self.config)
        self.assertEqual(after.pop("mcp_servers"), {"shell": {"command": "shell-tool"}})
        self.assertEqual(after.pop("mcp")["max_rounds"], S.TURBO.MCP_ROUNDS)
        self.assertEqual(after, before)

    def test_status_uses_polystrata_endpoint_only_when_active(self):
        ready = {"status": "ok", "loaded": True, "model": "qwen4-iq4", "max_context": 262144}
        with patch.object(P, "health", return_value=ready), patch.object(P, "owned_process",
                return_value={"pid": 20, "model": self.poly_model["id"]}), patch.object(C, "fetch_json") as fetch:
            fetch.side_effect = lambda path, **kwargs: {"live": {"state": "idle"}} if path == "/metrics" else None
            status = S.status()
        fetch.assert_any_call("/metrics", base=P.URL)
        self.assertEqual(status["server"]["engine"], "polystrata")
        self.assertEqual(status["server"]["url"], P.URL)
        self.assertEqual(status["server"]["context"], 262144)
        self.assertTrue(status["server"]["managed"])


class NativeStrataModels(unittest.TestCase):
    def test_nemochonk_has_one_entry_under_its_own_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nemo = root / "models" / "nemochonk"
            nemo.mkdir(parents=True)
            model = nemo / C.NEMOCHONK_FILE
            model.touch()
            with patch.object(C, "MODEL_ROOTS", [root]):
                self.assertEqual(C.installed_models(), [])
                model.with_name(model.name + ".done").touch()
                (found,) = C.installed_models()
                self.assertEqual((found["id"], found["family"], found["model"]),
                                 ("nemochonk-iq2-xxs", "nemochonk", "GSQ-RCO-IQ2_XXS"))
                self.assertIn("256k", found["contexts"])
                self.assertEqual(C.preset_name(found["id"], "256k"), "sw-nemochonk-iq2-xxs-256k")

    def test_uncensored_build_starts_from_its_own_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = C.CUSTOM_BUILDS["qwen4-35b-a3b"]
            model = Path(tmp) / "models" / "qwen4-35b-a3b" / build["file"]
            model.parent.mkdir(parents=True)
            model.touch()
            with patch.object(C, "MODEL_ROOTS", [Path(tmp)]):
                self.assertEqual(C.installed_models(), [])               # still downloading
                Path(str(model) + ".done").touch()
                (found,) = C.installed_models()
                self.assertEqual((found["id"], found["path"]), (build["id"], str(model)))

                def now(target, args, daemon):
                    return Mock(start=lambda: target(*args))
                with patch.object(S.threading, "Thread", side_effect=now), patch.object(S, "release_poly_for_strata", return_value=True), \
                        patch.object(C, "stop_serve", return_value=True), patch.object(C, "last", return_value={}), \
                        patch.object(C, "saved_preset", return_value={}), patch.object(C, "LAST_FILE", Path(tmp) / "last.json"), \
                        patch.object(C, "LOG_FILE", Path(tmp) / "log"), patch.object(C, "run_strata", return_value=True) as start:
                    self.assertEqual(S.start_action("switch", {"model": found["id"], "context": "256k"})[0], 202)
                args = start.call_args.args[0]
                self.assertEqual(args[args.index("--model-path") + 1], str(model))
                self.assertNotIn("--model", args)

    def test_active_engine_log_comes_from_live_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "launch"
            folder.mkdir()
            (folder / "sw-nemochonk-iq2-xxs-256k.engine.log").touch()
            (folder / "other.engine.log").touch()
            with patch.object(C.AP, "STRATA_HOME", tmp), patch.object(C, "fetch_json") as fetch:
                fetch.return_value = {"file": "sw-nemochonk-iq2-xxs-256k.json"}
                self.assertEqual(Path(C.active_launch_log()).name, "sw-nemochonk-iq2-xxs-256k.engine.log")
                self.assertEqual(fetch.call_args.args, ("/config",))
                fetch.return_value = {"file": "../other.json"}
                self.assertEqual(C.active_launch_log(), "")


class Workspace(unittest.TestCase):
    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, daemon=True).start()
        return server.server_port

    def request(self, port, route, *, post=None, origin=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=4)
        self.addCleanup(conn.close)
        headers = {"Content-Type": "application/json", "Origin": origin} if origin else {}
        conn.request("GET" if post is None else "POST", route, post, headers)
        reply = conn.getresponse()
        return reply.status, reply.read()

    def test_repairs_missing_mermaid_in_the_newest_workspace(self):
        from apply_ui_patch import apply, web_dirs

        with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", {"LOCALAPPDATA": home}):
            root = Path(home) / "Strata" / "components" / "control"
            page = ('<head><link rel="stylesheet" href="web/app.css"></head>'
                    '<script src="web/app.js"></script>')
            for version in ("0.2.41", "0.2.42"):
                web = root / version / "serve" / "web"
                web.mkdir(parents=True)
                (web / "index.html").write_text(page, encoding="utf-8")
                apply(web)
            old, current = web_dirs()
            mermaid = current / "rt-mermaid.min.js"
            expected = mermaid.read_bytes()
            mermaid.unlink()
            self.assertEqual(S.workspace.installed_web(), old)

            port = self.serve(S.Handler)
            with patch.object(S, "PORT", port):
                self.assertEqual(self.request(port, "/alter/")[0], 200)
                self.assertEqual(S.workspace.installed_web(), current)
                self.assertEqual(self.request(port, "/alter/web/rt-mermaid.min.js"), (200, expected))

    def test_same_page_and_streaming_chat_across_both_engines(self):
        class Model(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                payload = {"port": self.server.server_port, "path": self.path, "model": body.get("model")}
                self.wfile.write(b"data: " + json.dumps(payload).encode() + b"\n\n")

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        web = Path(folder.name)
        (web / "index.html").write_text(
            '<head></head><main><form id="composer"><textarea></textarea></form>'
            '<script src="web/richtext-code.js"></script><script src="web/richtext-files.js"></script></main>',
            encoding="utf-8",
        )
        (web / "richtext-code.js").write_text("/* Code and Chat */", encoding="utf-8")
        port = self.serve(S.Handler)
        servers = {engine: self.serve(Model) for engine in ("strata", "polystrata")}
        state = {"engine": "strata", "busy": False}
        body = '{"model":"old-id","messages":[],"stream":true}'
        origin = f"http://127.0.0.1:{port}"
        with patch.object(S, "PORT", port), patch.object(S, "code_engine", return_value=state), \
                patch.object(S.workspace, "installed_web", return_value=web), \
                patch.object(S.workspace.model_backend, "PORTS", servers):
            page = self.request(port, "/alter/")
            self.assertEqual(page[0], 200)
            self.assertIn(b'<form id="composer">', page[1])
            self.assertIn(b'richtext-files.js', page[1])
            self.assertIn(b'/alter/workspace.js', page[1])
            for engine, expected_port in servers.items():
                state["engine"] = engine
                self.assertEqual(self.request(port, "/alter/"), page)
                self.assertEqual(self.request(port, "/alter/web/richtext-code.js")[0], 200)
                code, response = self.request(port, "/alter/v1/chat/completions", post=body, origin=origin)
                self.assertEqual(code, 200)
                self.assertEqual(json.loads(response.removeprefix(b"data: ")),
                                 {"port": expected_port, "path": "/v1/chat/completions", "model": None})
            self.assertEqual(self.request(port, "/code")[0], 303)
            self.assertEqual(self.request(port, "/alter/v1/chat/completions", post=body, origin="http://example.org")[0], 403)
            self.assertEqual(self.request(port, "/alter/web/../model_backend.py")[0], 404)
            state["busy"] = True
            self.assertEqual(self.request(port, "/alter/"), page)
            self.assertEqual(self.request(port, "/alter/v1/chat/completions", post=body, origin=origin)[0], 409)


if __name__ == "__main__":
    unittest.main()
