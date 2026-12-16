"""Coverage (ADR 0021): what the rules decide without the model is not sent to it, the oldest threads are read
first, and metrics.json names every part of the coverage share."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from followthrough import agents, config, coverage, measure, sweep
from followthrough.agents import ReadOutcome, ReadReport
from followthrough.rules import FIX_RELEASED, FOLLOW_UP_DUE, NO_ACTION, READY_TO_VERIFY, Decision
from followthrough.state import Checked, ThreadState

ROOT = Path(__file__).resolve().parents[1]
CACHE = {"enabled": True, "cache_dir": "state/readings"}
NOW = datetime(2026, 11, 20, 9, tzinfo=UTC)


@pytest.fixture()
def snap():
    return json.loads((ROOT / "fixtures/sandbox-repo.json").read_text(encoding="utf-8"))


@pytest.fixture()
def good(snap):
    states = json.loads((ROOT / "fixtures/sandbox-states.json").read_text(encoding="utf-8"))
    return {o.number: o for o in sweep.read_with_states(snap, states).outcomes}


def _policy(**sweep_cfg):
    policy = copy.deepcopy(config.load("policy"))
    policy["sweep"].update(sweep_cfg)
    return policy


def _fake_reader(monkeypatch, good, calls):
    def fake_read(snapshot, numbers, **kwargs):
        numbers = list(numbers)
        calls.append(numbers)
        return ReadReport(outcomes=[good[n] for n in numbers], session_id="s")

    monkeypatch.setattr(agents, "read_threads", fake_read)
    monkeypatch.setattr(agents, "write_agents_json", lambda root, models: root / "agents.json")


def _labelled(snap, number, label):
    for thread in snap["threads"]:
        if thread["number"] == number:
            thread["labels"] = [label]
    return snap


def test_threads_the_rules_decide_alone_never_reach_the_model(tmp_path, snap, good, monkeypatch):
    """#105 has its fix in the latest release; #101 carries one mapped status label."""
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    snap = _labelled(snap, 101, "status:awaiting-contributor")
    report = sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=["release", "label"]))
    assert 105 not in calls[0] and 101 not in calls[0]
    sources = {o.number: o.source for o in report.outcomes}
    assert sources[105] == coverage.RELEASE and sources[101] == coverage.LABEL
    counts = report.counts()
    assert counts["decided_without_model"] == 2 and counts["failed"] == 0 and counts["threads"] == 6


def test_the_oldest_unchanged_threads_go_to_the_model_first(tmp_path, snap, good, monkeypatch):
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    sweep.read_with_model(snap, NOW, tmp_path, CACHE,
                          policy=_policy(skip_model=["release"], read_order="least_recently_updated"))
    assert calls == [[102, 101, 104, 103, 106]]
    report = sweep.read_with_model(snap, NOW, tmp_path / "b", CACHE, policy=_policy(skip_model=["release"]))
    assert [o.number for o in report.outcomes] == [t["number"] for t in snap["threads"]]  # digest keeps snapshot order


def test_empty_skip_list_and_snapshot_order_restore_the_old_sweep(tmp_path, snap, good, monkeypatch):
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=[], read_order="snapshot"))
    assert calls == [[t["number"] for t in snap["threads"]]]


def test_a_cached_reading_is_still_used_for_a_thread_the_rules_could_decide(tmp_path, snap, good, monkeypatch):
    calls: list[list[int]] = []
    _fake_reader(monkeypatch, good, calls)
    sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=[]))
    second = sweep.read_with_model(snap, NOW, tmp_path, CACHE, policy=_policy(skip_model=["release", "label"]))
    assert len(calls) == 1 and {o.source for o in second.outcomes} == {"cache"}


def test_unknown_names_fail_loudly(snap):
    with pytest.raises(ValueError):
        coverage.read_order(snap["threads"], [101], "newest")
    with pytest.raises(ValueError):
        coverage.split(snap, _policy(skip_model=["model"]), [101])


def test_an_unread_unlabelled_thread_with_a_released_fix_is_still_ready_to_verify(snap):
    """Before ADR 0021 an unread thread got no decision even when the fix was in the release."""
    policy = _policy()
    policy["labels"] = {**policy["labels"], "label_first": False}
    report = ReadReport(outcomes=[ReadOutcome(105, source=coverage.RELEASE)], session_id="s")
    [(_, decision)] = sweep.decide_all(snap, report, NOW, policy)
    assert decision is not None and decision.action == READY_TO_VERIFY


def _rows():
    def ok(n, source):
        return ReadOutcome(n, checked=Checked(ThreadState(number=n, kind="other", waiting_on="maintainer",
                                                          confidence=0.9)), source=source)

    rejected = ReadOutcome(4, checked=Checked(ThreadState(number=4, kind="other", waiting_on="maintainer",
                                                          confidence=0.9), ["eta_not_found"]), source="output_type")
    def by_label(n):
        return Decision(n, FOLLOW_UP_DUE, "request_unanswered", source=coverage.LABEL)

    released = Decision(5, READY_TO_VERIFY, FIX_RELEASED)
    unclear = Decision(4, NO_ACTION, "unclear")  # what the rules make of a rejected reading
    return [(ok(1, "output_type"), Decision(1, NO_ACTION, "nothing_pending")), (ok(2, "cache"), unclear),
            (ReadOutcome(3, source=coverage.LABEL), by_label(3)), (ReadOutcome(5, source=coverage.RELEASE), released),
            (rejected, unclear), (ReadOutcome(6, error="provider_error"), None),
            (ReadOutcome(7, error="budget_stopped"), None), (ReadOutcome(8, error="invalid_output"), by_label(8))]


def test_coverage_names_every_part_and_counts_each_thread_once():
    cov = coverage.coverage(_rows())
    assert cov["parts"] == {"new_readings": 1, "cached_readings": 1, "decided_by_label": 2,
                            "decided_by_release": 1, "guard_rejected": 1, "read_failed": 1, "not_reached": 1}
    assert cov["open_threads"] == 8 and cov["covered"] == 5 and cov["share"] == 0.625
    assert sum(cov["parts"].values()) == cov["open_threads"]


def test_metrics_json_carries_the_coverage_share():
    start = datetime(2026, 12, 16, tzinfo=UTC)
    digest = {"threads": 8, "counts": {}, "read_failed": 3, "stopped": None}
    rows = _rows()
    metrics = measure.build(repo="o/r", mode="live", started=start, finished=start, digest=digest,
                            outcomes=[o for o, _ in rows], reading=None, requests=None,
                            limits={"max_minutes": 20, "usd_max_per_sweep": 1.0}, rows=rows)
    assert metrics["coverage"]["share"] == 0.625
    assert "number" not in json.dumps(metrics["coverage"])  # counts only
