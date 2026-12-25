"""Strata's reported active KV placement and parked conversation storage."""
from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path
import re

import alter_paths as AP
from metrics import read_metrics
from reply_trace import numbers

LOG_WINDOW = 2 << 20
START = re.compile(r"^\[strata\] (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) engine started: ", re.M)
AMOUNT = r"(\d{1,6}(?:\.\d{1,6})?)"
STREAM = re.compile(r"^strata generate: KV streaming: (\d{1,9}) of (\d{1,9}) cells per QSA layer in VRAM, "
                    r"(?:the K/V in " + AMOUNT + r" GiB of pinned RAM|lazy host K/V pinned to \d{1,9} cells \("
                    + AMOUNT + r" GiB of " + AMOUNT + r" GiB reserved\))")
ELASTIC = re.compile(r"^(?:strata generate: )?elastic K/V: (\d{1,9}) of (\d{1,9}) cells in VRAM \("
                     + AMOUNT + r" of " + AMOUNT + r" GiB\)")
GROWN = re.compile(r"^strata: K/V grown to (\d{1,9}) cells \(" + AMOUNT + r" GiB\);")
Q4_MAPPED = re.compile(r"^kv: " + AMOUNT + r" of " + AMOUNT + r" GiB mapped under \d+ pools \(virtual, grows with the context\)")
Q4_GROWN = re.compile(r"^q4lite elastic: KV grows to (\d{1,9}) cells \(")
CONFIG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,160}\.json")


def parse_log(text, started_at):
    """Use only the last engine start, with no inference from requested launch flags."""
    start = next(reversed(list(START.finditer(text))), None)
    if start is None:
        return {}
    try:
        if datetime.fromisoformat(start[1]).timestamp() > started_at:
            return {}
    except (OSError, OverflowError, ValueError):
        return {}

    result = {}
    for line in text[start.end():].splitlines():
        if match := STREAM.match(line):
            cells, total = int(match[1]), int(match[2])
            if not 0 < cells <= total:
                continue
            result = {"mode": "streaming", "gpu_cells": cells, "context_cells": total}
            if match[3] is not None:
                result["ram_gib"] = float(match[3])
            else:
                result.update(mode="lazy_streaming", ram_start_gib=float(match[4]), ram_reserved_gib=float(match[5]))
        elif match := ELASTIC.match(line):
            result = {"mode": "elastic", "gpu_cells": int(match[1]), "context_cells": int(match[2]),
                      "gpu_gib": float(match[3])}
        elif match := Q4_MAPPED.match(line):
            result = {"mode": "elastic", "gpu_gib": float(match[1])}
        elif (match := GROWN.match(line)) and result.get("mode") in (None, "elastic"):
            result.update(mode="elastic", gpu_cells=int(match[1]), gpu_gib=float(match[2]))
        elif (match := Q4_GROWN.match(line)) and result.get("mode") in (None, "elastic"):
            result.update(mode="elastic", gpu_cells=int(match[1]))
            # These builds log the new cell count but no new allocation size.
            result.pop("gpu_gib", None)
    return result


@lru_cache(maxsize=16)
def log_report(path, stamp, size, started_at):
    with path.open("rb") as handle:
        handle.seek(max(0, size - LOG_WINDOW))
        data = handle.read(LOG_WINDOW)
    return parse_log(data.decode("utf-8", errors="replace"), started_at)


def reported_placement(engine, started_at):
    # The live server names its run config. Derive the standard launch-log filename
    # from that basename only. Do not pick some other launch's most recent log.
    config = read_metrics(engine.base + "/config", limit=64_000)
    name = config.get("file")
    if not isinstance(name, str) or not CONFIG.fullmatch(name):
        return {}
    try:
        folder = Path(AP.STRATA_HOME, "launch").resolve()
        config_path = (folder / name).resolve()
        if config_path.parent != folder or not config_path.is_file():
            return {}
        with config_path.open("rb") as handle:
            local = json.loads(handle.read(256_000))
        log = local.get("log") if isinstance(local, dict) else None
        if not isinstance(log, str):
            return {}
        path = Path(log).resolve()
        if path.parent != folder or path.name != name[:-5] + ".engine.log" or not path.is_file():
            return {}
        stat = path.stat()
        return dict(log_report(path, stat.st_mtime_ns, stat.st_size, started_at))
    except (OSError, RuntimeError, ValueError):
        return {}


def cache_summary(engine, started_at, payload):
    if engine.name != "strata":
        return {}
    data = reported_placement(engine, started_at)
    cache = payload.get("conversation_cache")
    if isinstance(cache, dict) and (cache.get("enabled") is True or cache.get("parked")):
        parked = numbers(cache, "bytes", "parked")
        if "bytes" in parked:
            data["parked_ram_bytes"] = parked["bytes"]
        if "parked" in parked:
            data["parked_count"] = parked["parked"]
    return data
