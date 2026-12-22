"""Verify the frontier review handoff and evidence with a stand-in provider."""

from contextlib import ExitStack
import json
from pathlib import Path
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
# The review contract never reads OS credentials, including on Windows.
with patch.dict(sys.modules, {"frontier_keys": ModuleType("frontier_keys")}):
    import frontier as F


class Handoff(unittest.TestCase):
    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temporary)
        sent = self.root / "sent"
        sent.mkdir()
        self.ledger = self.root / "ledger.jsonl"
        stack = self.enterContext(ExitStack())
        for name, value in (("SENT", sent), ("LEDGER", self.ledger), ("PROVIDER_STATE", self.root / "providers.json"),
                            ("log", lambda _message: None)):
            stack.enter_context(patch.object(F, name, value))
        stack.enter_context(patch.object(F, "settings", return_value={**F.DEFAULTS, "level": "light", "provider": "openrouter"}))
        stack.enter_context(patch.object(F, "price", return_value=(1.0, 1.0)))
        stack.enter_context(patch.object(F.P, "chain", return_value=["openrouter"]))
        self.provider = stack.enter_context(patch.object(F, "_ask", return_value={"text": '{"verdict":"pass"}',
                                                                                 "cost": 0.0001, "in": 24, "out": 8}))

    def test_allowed_review_records_reply_and_cost(self):
        (self.root / "frontier.json").write_text('{"allowed":true}', encoding="utf-8")
        with patch.object(F, "budget_left", return_value={"session": 1, "day": 1, "month": 1}):
            result = F.call("final check", "Check the proposed reorder threshold against the sample cases.",
                            project="fixture", pdir=str(self.root), session="fixture-session", model="fixture-model", json_mode=True)
        self.provider.assert_called_once()
        self.assertEqual(json.loads(result["text"])["verdict"], "pass")
        record = json.loads(self.ledger.read_text(encoding="utf-8"))
        self.assertEqual((record["id"], record["ok"], record["cost"], record["in"], record["out"]),
                         (result["id"], True, 0.0001, 24, 8))

    def test_unapproved_project_and_exhausted_budget_stop_before_provider(self):
        with self.assertRaisesRegex(F.Refused, "project is not allowed"):
            F.call("final check", "Check the reorder fixture.", pdir=str(self.root), model="fixture-model")
        (self.root / "frontier.json").write_text('{"allowed":true}', encoding="utf-8")
        with patch.object(F, "budget_left", return_value={"session": 0, "day": 0, "month": 0}):
            with self.assertRaisesRegex(F.Refused, "budget"):
                F.call("final check", "Check the reorder fixture.", pdir=str(self.root), model="fixture-model")
        self.provider.assert_not_called()
        self.assertFalse(self.ledger.exists())


if __name__ == "__main__":
    unittest.main()
