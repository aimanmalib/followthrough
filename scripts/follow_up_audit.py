"""Re-check the FOLLOW_UP_DUE items of one live digest against the GitHub timeline (ADR 0025).

For each FOLLOW_UP_DUE item (at most `config/ops.toml [audit] max_threads`) the script reads the issue and its
timeline with GET requests only, ignores every event after the digest's `as_of`, and gives one verdict:

- due: the last maintainer request is after the contributor's last event and at least `follow_up_days` before as_of
- replied: the contributor answered after the last maintainer request
- early: the last maintainer request is fewer than `follow_up_days` before as_of
- no_request: no maintainer comment or review on the thread before as_of
- error: GitHub did not answer for this thread

Maintainer = `author_association` in `[audit] maintainer_associations` (not the thread author). Contributor = the
thread author; on a pull request a pushed commit also counts as a contributor event. The printed JSON holds counts
only, split by digest `source` (label / reading). Thread numbers go only to `--detail`, a file outside git.

    uv run python scripts/follow_up_audit.py out/<YYYY-MM-DD>/digest.json [--detail out/<YYYY-MM-DD>/audit-detail.json]
"""

from __future__ import annotations

import argparse
import collections
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from followthrough import config
from followthrough.github import GitHub, GitHubError
from followthrough.state import parse_ts

ROOT = Path(__file__).resolve().parents[1]
DUE_ACTION = "FOLLOW_UP_DUE"
VERDICTS = ("due", "replied", "early", "no_request", "error")


def _events(issue: dict[str, Any], timeline: list[dict[str, Any]], audit_cfg: dict[str, Any]) -> list[tuple]:
    """(time, role) for every maintainer request and contributor event; role is 'maintainer' or 'contributor'."""
    author = ((issue.get("user") or {}).get("login") or "").lower()
    maintainer = set(audit_cfg["maintainer_associations"])
    review_states = {s.lower() for s in audit_cfg["review_states"]}
    out: list[tuple] = [(parse_ts(issue["created_at"]), "contributor")]
    for event in timeline:
        kind = event.get("event")
        if kind == "committed":
            if "pull_request" in issue and (event.get("author") or {}).get("date"):
                out.append((parse_ts(event["author"]["date"]), "contributor"))
            continue
        if kind == "commented":
            when = event.get("created_at")
        elif kind == "reviewed":
            when = event.get("submitted_at")
        else:
            continue
        if not when:
            continue
        login = ((event.get("user") or {}).get("login") or "").lower()
        if login == author:
            out.append((parse_ts(when), "contributor"))
        elif event.get("author_association") in maintainer:
            if kind == "reviewed" and (event.get("state") or "").lower() not in review_states:
                continue
            out.append((parse_ts(when), "maintainer"))
    return out


def verdict(events: list[tuple], as_of: datetime, follow_up_days: int) -> tuple[str, datetime | None]:
    """One verdict from (time, role) events; events after as_of do not count."""
    seen = [(when, role) for when, role in events if when <= as_of]
    requests = [when for when, role in seen if role == "maintainer"]
    if not requests:
        return "no_request", None
    last_request = max(requests)
    replies = [when for when, role in seen if role == "contributor"]
    if replies and max(replies) > last_request:
        return "replied", last_request
    if as_of - last_request >= timedelta(days=follow_up_days):
        return "due", last_request
    return "early", last_request


def audit(digest: dict[str, Any], client: Any, policy: dict[str, Any], ops: dict[str, Any]) -> dict[str, Any]:
    """Counts for the public report; per-thread rows under `_detail` (never printed, see `public`)."""
    audit_cfg = ops["audit"]
    days = int(policy["windows"]["follow_up_days"])
    as_of = parse_ts(digest["as_of"])
    owner, repo = digest["repo"].split("/", 1)
    due_items = [i for i in digest["items"] if i["action"] == DUE_ACTION]
    picked = due_items[: int(audit_cfg["max_threads"])]
    verdicts: collections.Counter = collections.Counter()
    by_source: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    detail: list[dict[str, Any]] = []
    matches = 0
    for item in picked:
        request: datetime | None = None
        try:
            issue = client.issue(owner, repo, item["number"])
            found, request = verdict(_events(issue, client.timeline(owner, repo, item["number"]), audit_cfg),
                                     as_of, days)
        except GitHubError:
            found = "error"
        requested_on = (item.get("dates") or {}).get("requested_on")
        same_day = bool(found == "due" and request and requested_on and request.date().isoformat() == requested_on)
        matches += same_day
        verdicts[found] += 1
        by_source[str(item.get("source"))][found] += 1
        detail.append({"number": item["number"], "source": item.get("source"), "verdict": found,
                       "last_request": request.isoformat() if request else None,
                       "digest_requested_on": requested_on, "same_day": same_day})
    return {
        "as_of": digest["as_of"],
        "follow_up_days": days,
        "maintainer_associations": list(audit_cfg["maintainer_associations"]),
        "follow_up_due_in_digest": len(due_items),
        "audited": len(picked),
        "not_audited": len(due_items) - len(picked),
        "verdicts": {v: verdicts[v] for v in VERDICTS},
        "by_source": {src: {v: counts[v] for v in VERDICTS} for src, counts in sorted(by_source.items())},
        "requested_on_matches": matches,
        "_detail": detail,
    }


def public(report: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in report.items() if not k.startswith("_")}


def check_detail_path(path: Path, policy: dict[str, Any]) -> None:
    """The per-thread file names third-party threads: only outside the repo or under the ignored output dir."""
    target = path.resolve()
    if not target.is_relative_to(ROOT) or target.is_relative_to((ROOT / policy["sweep"]["output_dir"]).resolve()):
        return
    raise SystemExit(f"--detail must be outside the repository or under {policy['sweep']['output_dir']}/")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("digest", type=Path, help="digest.json of a live sweep")
    parser.add_argument("--detail", type=Path, help="per-thread rows (thread numbers); outside git only")
    args = parser.parse_args()
    policy, ops = config.load("policy"), config.load("ops")
    if args.detail:
        check_detail_path(args.detail, policy)
    digest = json.loads(args.digest.read_text(encoding="utf-8"))
    client = GitHub(policy)
    report = audit(digest, client, policy, ops)
    client.save_cache()
    report["get_requests"] = len(client.requests)
    if args.detail:
        args.detail.parent.mkdir(parents=True, exist_ok=True)
        args.detail.write_text(json.dumps(report["_detail"], indent=1) + "\n", encoding="utf-8")
    print(json.dumps(public(report), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
