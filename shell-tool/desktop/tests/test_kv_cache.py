"""Check only what Strata actually reported, using known engine log formats."""
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import kv_cache
from model_backend import Engine


START = "[strata] 2026-12-23 19:13:27 engine started: strata.exe --serve --kv int8\n"
STARTED = datetime.fromisoformat("2026-12-23T19:14:00").timestamp()
STREAM = "strata generate: KV streaming: 32768 of 262144 cells per QSA layer in VRAM, the K/V in 2.58 GiB of pinned RAM\n"


class KVCache(unittest.TestCase):
    def test_streaming_confirms_gpu_cells_and_ram_without_guessing_gpu_bytes(self):
        data = kv_cache.parse_log(START + STREAM + "strata serve: KV streaming: 97.73% of 42 block reads hit VRAM, 100.5 MiB read from RAM\n", STARTED)
        self.assertEqual(data, {"mode": "streaming", "gpu_cells": 32768, "context_cells": 262144, "ram_gib": 2.58})

    def test_elastic_growth_keeps_only_reported_allocation(self):
        native = "strata generate: elastic K/V: 16384 of 131072 cells in VRAM (0.21 of 1.42 GiB); the expert cache\n"
        grown = "strata: K/V grown to 49152 cells (0.56 GiB); the expert cache gave 217 slots for it\n"
        self.assertEqual(kv_cache.parse_log(START + native + grown, STARTED),
                         {"mode": "elastic", "gpu_cells": 49152, "context_cells": 131072,
                          "gpu_gib": 0.56})
        mapped = "kv: 0.12 of 1.42 GiB mapped under 10 pools (virtual, grows with the context)\n"
        cells = "q4lite elastic: KV grows to 22016 cells (0 chunks from free card memory, 20 taken from the experts)\n"
        data = kv_cache.parse_log(START + mapped + cells, STARTED)
        self.assertEqual(data["gpu_cells"], 22016)
        self.assertNotIn("gpu_gib", data)
        self.assertNotIn("ram_gib", data)

    def test_lazy_pinned_amount_is_labeled_as_a_startup_reading(self):
        log = START + "strata generate: KV streaming: 32768 of 262144 cells per QSA layer in VRAM, lazy host K/V pinned to 8192 cells (0.08 GiB of 2.58 GiB reserved)\n"
        self.assertEqual(kv_cache.parse_log(log, STARTED),
                         {"mode": "lazy_streaming", "gpu_cells": 32768, "context_cells": 262144,
                          "ram_start_gib": 0.08, "ram_reserved_gib": 2.58})

    def test_ignores_requested_flags_and_logs_from_a_different_start(self):
        self.assertEqual(kv_cache.parse_log(START + STREAM + START.replace("19:13:27", "19:13:45"), STARTED), {})
        self.assertEqual(kv_cache.parse_log(START.replace("19:13:27", "19:15:27") + STREAM, STARTED), {})
        self.assertEqual(kv_cache.parse_log(STREAM, STARTED), {})
        self.assertEqual(kv_cache.parse_log(START + "strata: cannot pin 5 GiB\n", STARTED), {})

    def test_only_the_active_launch_log_is_selected_and_parked_ram_is_separate(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp, "launch")
            folder.mkdir()
            path = folder / "compact-256k.engine.log"
            path.write_text(START + STREAM, encoding="utf-8")
            (folder / "compact-256k.json").write_text(json.dumps({"log": str(path)}), encoding="utf-8")
            (folder / "other.engine.log").write_text(START + STREAM.replace("2.58", "99"), encoding="utf-8")
            payload = {"conversation_cache": {"enabled": True, "parked": 2, "bytes": 1048576}}
            with patch.object(kv_cache.AP, "STRATA_HOME", temp), patch.object(
                    kv_cache, "read_metrics", return_value={"file": "compact-256k.json"}) as get:
                data = kv_cache.cache_summary(Engine(), STARTED, payload)
                self.assertEqual(data["ram_gib"], 2.58)
                self.assertEqual(data["parked_ram_bytes"], 1048576)
                self.assertEqual(data["parked_count"], 2)
                get.assert_called_once_with("http://127.0.0.1:8080/config", limit=64_000)
                self.assertEqual(kv_cache.cache_summary(Engine("polystrata"), STARTED, payload), {})
                get.return_value = {"file": "../compact-256k.json"}
                self.assertEqual(kv_cache.cache_summary(Engine(), STARTED, {}), {})
