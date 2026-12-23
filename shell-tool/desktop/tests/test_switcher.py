"""Exercise model selection and launch safety with fake engines and temporary presets."""
import json
from pathlib import Path
import sys
import tempfile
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
        step = lambda name: lambda *a: order.append(name) or True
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
            self.assertEqual(cmd, [str(P.PYTHON), str(P.SERVER), "--engine", "strata", "--config", str(self.config),
                                   "--host", "127.0.0.1", "--port", "8081", "--ready-file", str(P.READY_FILE)])
            self.assertEqual(kw["cwd"], P.TERMINAL)
            P.READY_FILE.write_text(json.dumps({"pid": 20, "api_url": P.URL,
                                                "model_id": "qwen4-iq4", "model_state": "ready"}))
            return Mock(pid=20, poll=lambda: None)

        with patch.object(C, "port_in_use", return_value=False), patch.object(P, "creation_time", return_value=42), \
                patch.object(P.subprocess, "Popen", side_effect=start), \
                patch.object(P, "health", return_value={"loaded": True, "model": "qwen4-iq4", "max_context": 262144}):
            self.assertTrue(P.start(self.poly_model, Mock()))
            self.assertEqual(P.owned_process()["pid"], 20)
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


if __name__ == "__main__":
    unittest.main()
