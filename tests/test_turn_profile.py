"""scripts/turn_profile.py: the real reader on the replayed fixture, every turn in its own session, nothing missed."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("turn_profile", ROOT / "scripts/turn_profile.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_sessions_are_unique_even_for_the_same_thread():
    session = _script()._unique_sessions()
    ids = {session("sweep:o__r:20261120", 101) for _ in range(5)}
    assert len(ids) == 5 and all(i.startswith("sweep:o__r:20261120:101:") for i in ids)


def test_two_rounds_on_two_workers_replay_every_answer(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    run = _script().profile(workers=2, rounds=2, latency_ms=0)
    assert run["replay_misses"] == 0 and run["turns"] == run["ok"] == 10  # 5 fixture threads go to the model
    assert run["model_requests_in_flight"]["max"] <= 2
    assert run["per_turn"]["llm_calls"] > 0 and run["per_turn"]["cpu_s"] > 0
