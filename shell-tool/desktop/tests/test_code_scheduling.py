"""Queue order, aging, cancellation and Code-stream integration for P03."""

from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research"))
from benchmark_code_scheduling import BACKGROUND_COUNT, MARKER, trial
from benchmark_long_session import load_agent


class CodeScheduling(unittest.TestCase):
    def test_foreground_priority_preserves_verified_background_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            agent = load_agent(root)

            def send(request, **kwargs):
                body = json.loads(request.data)
                self.assertTrue(body["stream"])
                prompt = body["messages"][-1]["content"]
                answer = MARKER if MARKER in prompt else ", ".join(str(value) for value in range(1, BACKGROUND_COUNT + 1))
                delta = {"choices": [{"delta": {"content": answer}, "finish_reason": "stop"}]}
                return io.BytesIO(b"data: " + json.dumps(delta).encode() + b"\n\n")

            with patch.object(agent.urllib.request, "urlopen", side_effect=send):
                fifo = trial(agent, root, "fixture-model", 262144, "fifo", 1)
                priority = trial(agent, root, "fixture-model", 262144, "priority", 1)
            self.assertTrue(fifo["verified"], fifo)
            self.assertTrue(priority["verified"], priority)
            self.assertEqual(priority["order"], ["foreground", "background"])
            self.assertEqual(fifo["order"], ["background", "foreground"])

    def test_aged_background_work_advances_and_queue_releases_after_error(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = load_agent(Path(folder))
            now = [0]
            lane = agent.code_lane.InferenceLane(clock=lambda: now[0])
            background_waiting, foreground_waiting = threading.Event(), threading.Event()
            order = []

            def turn(owner, entered):
                with lane.acquire(owner, priority=True, stopped=lambda: False, queued=lambda _: entered.set()):
                    order.append(owner)
                    if owner == "older":
                        raise ValueError("model failed")

            with ThreadPoolExecutor(max_workers=2) as pool:
                with lane.acquire("current", priority=False, stopped=lambda: False, queued=lambda _: None):
                    background = pool.submit(turn, "older", background_waiting)
                    self.assertTrue(background_waiting.wait(2))
                    now[0] = 10
                    lane.focus("new")
                    foreground = pool.submit(turn, "new", foreground_waiting)
                    self.assertTrue(foreground_waiting.wait(2))
                    now[0] = 31
                with self.assertRaisesRegex(ValueError, "model failed"):
                    background.result(timeout=2)
                foreground.result(timeout=2)
            self.assertEqual(order, ["older", "new"])

    def test_cancelled_turn_does_not_dispatch_or_block_next(self):
        with tempfile.TemporaryDirectory() as folder:
            agent = load_agent(Path(folder))
            lane = agent.code_lane.InferenceLane()
            queued, stopped = threading.Event(), threading.Event()

            def turn():
                with lane.acquire("cancelled", priority=True, stopped=stopped.is_set, queued=lambda _: queued.set()):
                    self.fail("cancelled turn started")

            with ThreadPoolExecutor(max_workers=1) as pool:
                with lane.acquire("current", priority=False, stopped=lambda: False, queued=lambda _: None):
                    future = pool.submit(turn)
                    self.assertTrue(queued.wait(2))
                    stopped.set()
                    lane.wake()
                    with self.assertRaises(agent.code_lane.Cancelled):
                        future.result(timeout=2)
            with lane.acquire("next", priority=True, stopped=lambda: False, queued=lambda _: None) as (wait, _):
                self.assertIsNone(wait)


if __name__ == "__main__":
    unittest.main()
