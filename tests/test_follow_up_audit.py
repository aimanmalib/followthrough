"""scripts/follow_up_audit.py: FOLLOW_UP_DUE items re-checked against a synthetic GitHub timeline (no network)."""

import email.message
import importlib.util
import io
import json
import urllib.error
from pathlib import Path

import pytest

from followthrough import config
from followthrough.github import GitHub

ROOT = Path(__file__).resolve().parents[1]
AS_OF = "2026-12-16T00:00:00Z"
AUTHOR = "contrib"


def _script():
    spec = importlib.util.spec_from_file_location("follow_up_audit", ROOT / "scripts/follow_up_audit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _comment(login, assoc, when):
    return {"event": "commented", "user": {"login": login}, "author_association": assoc, "created_at": when}


def _review(login, assoc, when, state):
    return {"event": "reviewed", "user": {"login": login}, "author_association": assoc, "submitted_at": when,
            "state": state}


def _commit(when):
    return {"event": "committed", "author": {"name": "x", "date": when}}


class FakeClient:
    """Stands in for GitHub: issue() and timeline() from dicts, every call recorded."""

    def __init__(self, timelines, is_pr=()):
        self.timelines = timelines
        self.is_pr = set(is_pr)
        self.calls = []

    def issue(self, owner, repo, number):
        self.calls.append(("issue", number))
        item = {"number": number, "user": {"login": AUTHOR}, "author_association": "CONTRIBUTOR",
                "created_at": "2026-11-01T00:00:00Z"}
        if number in self.is_pr:
            item["pull_request"] = {}
        return item

    def timeline(self, owner, repo, number):
        self.calls.append(("timeline", number))
        return self.timelines[number]


def _digest(numbers, source="label"):
    items = [{"number": n, "action": "FOLLOW_UP_DUE", "source": source, "dates": {"requested_on": "2026-12-01"}}
             for n in numbers]
    items.append({"number": 999, "action": "NO_ACTION", "source": "reading", "dates": {}})
    return {"repo": "o/r", "as_of": AS_OF, "items": items}


TIMELINES = {
    1: [_comment(AUTHOR, "CONTRIBUTOR", "2026-11-20T00:00:00Z"), _comment("lead", "MEMBER", "2026-12-01T09:00:00Z")],
    2: [_comment("lead", "MEMBER", "2026-12-01T00:00:00Z"), _comment(AUTHOR, "CONTRIBUTOR", "2026-12-02T00:00:00Z")],
    3: [_comment("lead", "OWNER", "2026-12-12T00:00:00Z")],
    4: [_comment("passer-by", "NONE", "2026-12-01T00:00:00Z")],
}


def test_four_verdicts_from_synthetic_timelines():
    audit = _script().audit(_digest([1, 2, 3, 4]), FakeClient(TIMELINES), config.load("policy"), config.load("ops"))
    assert audit["verdicts"] == {"due": 1, "replied": 1, "early": 1, "no_request": 1, "error": 0}
    assert audit["audited"] == 4 and audit["follow_up_due_in_digest"] == 4
    assert audit["by_source"] == {"label": {"due": 1, "replied": 1, "early": 1, "no_request": 1, "error": 0}}
    assert audit["requested_on_matches"] == 1  # due threads only: thread 1 asked on the digest's requested_on


def test_events_after_as_of_are_ignored():
    late_reply = [_comment("lead", "MEMBER", "2026-12-01T00:00:00Z"), _comment(AUTHOR, "NONE", "2026-12-17T00:00:00Z")]
    late_request = [_comment("lead", "MEMBER", "2026-12-20T00:00:00Z")]
    audit = _script().audit(_digest([1, 2]), FakeClient({1: late_reply, 2: late_request}),
                            config.load("policy"), config.load("ops"))
    assert audit["verdicts"]["due"] == 1 and audit["verdicts"]["no_request"] == 1


def _ts(text):
    return _script().parse_ts(text)


def test_due_exactly_at_follow_up_days_and_early_one_second_before():
    verdict = _script().verdict
    request = [(_ts("2026-12-09T00:00:00Z"), "maintainer")]
    assert verdict(request, _ts("2026-12-16T00:00:00Z"), 7) == ("due", request[0][0])
    assert verdict(request, _ts("2026-12-15T23:59:59Z"), 7) == ("early", request[0][0])
    late = [(_ts("2026-12-09T00:00:01Z"), "maintainer")]
    assert verdict(late, _ts("2026-12-16T00:00:00Z"), 7)[0] == "early"


def test_reply_must_come_after_the_request_not_at_the_same_instant():
    verdict = _script().verdict
    asked = _ts("2026-12-09T00:00:00Z")
    as_of = _ts("2026-12-16T00:00:00Z")
    assert verdict([(asked, "maintainer"), (asked, "contributor")], as_of, 7)[0] == "due"
    later = _ts("2026-12-09T00:00:01Z")
    assert verdict([(asked, "maintainer"), (later, "contributor")], as_of, 7)[0] == "replied"


def test_events_exactly_at_as_of_count():
    verdict = _script().verdict
    as_of = _ts("2026-12-16T00:00:00Z")
    events = [(_ts("2026-12-01T00:00:00Z"), "maintainer"), (as_of, "contributor")]
    assert verdict(events, as_of, 7)[0] == "replied"


def test_window_and_associations_come_from_config():
    policy, ops = config.load("policy"), config.load("ops")
    module = _script()
    thread3 = {3: TIMELINES[3]}  # request 4 days before as_of
    short = {**policy, "windows": {**policy["windows"], "follow_up_days": 3}}
    assert module.audit(_digest([3]), FakeClient(thread3), short, ops)["verdicts"]["due"] == 1
    assert module.audit(_digest([3]), FakeClient(thread3), policy, ops)["verdicts"]["early"] == 1
    owners_only = {**ops, "audit": {**ops["audit"], "maintainer_associations": ["OWNER"]}}
    assert module.audit(_digest([1]), FakeClient(TIMELINES), policy, owners_only)["verdicts"]["no_request"] == 1
    one = {**ops, "audit": {**ops["audit"], "max_threads": 1}}
    capped = module.audit(_digest([1, 2, 3]), FakeClient(TIMELINES), policy, one)
    assert capped["audited"] == 1 and capped["not_audited"] == 2


def test_reviews_and_commits():
    policy, ops = config.load("policy"), config.load("ops")
    timelines = {
        5: [_review("lead", "MEMBER", "2026-12-01T00:00:00Z", "changes_requested")],
        6: [_review("lead", "MEMBER", "2026-12-01T00:00:00Z", "approved")],
        7: [_review("lead", "MEMBER", "2026-12-01T00:00:00Z", "changes_requested"), _commit("2026-12-03T00:00:00Z")],
    }
    audit = _script().audit(_digest([5, 6, 7]), FakeClient(timelines, is_pr={5, 6, 7}), policy, ops)
    assert audit["verdicts"] == {"due": 1, "replied": 1, "early": 0, "no_request": 1, "error": 0}


def test_output_is_counts_only_and_detail_is_separate():
    module = _script()
    audit = module.audit(_digest([1, 2]), FakeClient(TIMELINES), config.load("policy"), config.load("ops"))
    text = json.dumps(module.public(audit))
    assert "contrib" not in text and "lead" not in text and '"number"' not in text
    assert [row["number"] for row in audit["_detail"]] == [1, 2]
    assert "_detail" not in module.public(audit)


def test_detail_file_must_stay_out_of_git(tmp_path):
    module = _script()
    module.check_detail_path(tmp_path / "audit.json", config.load("policy"))
    module.check_detail_path(ROOT / "out" / "audit.json", config.load("policy"))
    with pytest.raises(SystemExit):
        module.check_detail_path(ROOT / "docs" / "audit.json", config.load("policy"))


def test_only_get_requests_reach_github(tmp_path):
    calls = []

    def opener(req, timeout=None):
        calls.append(req.get_method())
        raise urllib.error.HTTPError(req.full_url, 404, "not found", email.message.Message(), io.BytesIO(b""))

    gh = GitHub(config.load("policy"), env={}, opener=opener, root=tmp_path)
    audit = _script().audit(_digest([1]), gh, config.load("policy"), config.load("ops"))
    assert audit["verdicts"]["error"] == 1 and set(calls) == {"GET"}


def test_script_has_no_write_call():
    source = (ROOT / "scripts/follow_up_audit.py").read_text(encoding="utf-8")
    for word in ("POST", "PATCH", "PUT", "DELETE", ".post(", "post_comment"):
        assert word not in source
