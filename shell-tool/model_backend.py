"""A request's local inference engine, shared by Chat, Code and their helpers."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import http.client
import json
from pathlib import Path
import sys

ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import alter_paths as AP

PORTS = {"strata": 8080, "polystrata": 8081}
COMPLETIONS = "/v1/chat/completions"


@dataclass(frozen=True)
class Engine:
    name: str = "strata"
    generation: str = ""
    log: str = ""

    @property
    def base(self):
        return f"http://127.0.0.1:{PORTS[self.name]}"


DEFAULT = Engine()
current = ContextVar("model_backend", default=None)


def selected():
    """Read the active engine from Switcher, also supporting Strata-only installs."""
    conn = http.client.HTTPConnection("127.0.0.1", AP.SWITCHER_PORT, timeout=2)
    try:
        conn.request("GET", "/api/code-engine")
        reply = conn.getresponse()
        if reply.status == 404:
            return DEFAULT
        if reply.status != 200:
            raise RuntimeError("Switcher could not identify the active engine.")
        data = json.loads(reply.read(16_384))
    except ConnectionRefusedError:
        return DEFAULT
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError("Could not read the engine selection from Switcher.") from exc
    finally:
        conn.close()
    if not isinstance(data, dict) or data.get("engine") not in PORTS:
        raise RuntimeError("Switcher returned an unknown engine.")
    if data.get("busy"):
        raise RuntimeError("Switcher is changing engines. Wait until the model is ready, then try again.")
    return Engine(data["engine"], str(data.get("generation") or ""), str(data.get("log") or ""))


def active():
    return current.get() or selected()


@contextmanager
def using(engine):
    token = current.set(engine)
    try:
        yield engine
    finally:
        current.reset(token)


def base(default=DEFAULT.base):
    """An explicitly pinned request uses its engine. Standalone callers retain their default."""
    engine = current.get()
    return engine.base if engine else default
