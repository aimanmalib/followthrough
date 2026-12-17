# Release notes

## v1.1.0 (16 December 2026)

Second release of Follow-Through, on the OpenMinion SDK 0.1.27 (pinned). Every number below is from
[`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md); the full list of changes is in [`CHANGELOG.md`](CHANGELOG.md).

### What changed

- **SDK 0.1.27** (ADR 0018). The publisher now sends the explicit tool request `tool post_comment <JSON>`, so the
  posted comment is the approved draft, byte for byte. The key-free demo was recorded again.
- **The follow-up time comes from the post, not the model** (ADR 0019). The reader quotes the maintainer's follow-up;
  the code finds that post and takes its time. A quote from someone who is not a maintainer is rejected.
- **Label first** (ADR 0019). A thread with exactly one mapped status label is decided from the label, and the digest
  says so (`source: label`). Label agreement (`followthrough agree`) still never shows labels to the reader.
- **Coverage** (ADR 0021). The model only reads threads the rules cannot decide, oldest first, and `metrics.json`
  reports what share of open threads a sweep covered and how.
- `sweep --draft --out DIR` writes drafts under `DIR`. CI can be started by hand and runs `demo/run.sh` under bash 3.2.

### Measured

- Offline suite at the v1.1.0 tag: 391 tests, all passed in CI (Depot) on 16 December 2026, with no key and no network.
  The suite has grown since: 574 on 17 December 2026 (UTC) at commit ca26224 ([`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md)).
- Key-free demo: 86 recorded model answers used, 0 missed; the same digest and 4 drafts; booked USD 0.031594.
- Approval gate on 0.1.27, on the project's sandbox repository: `deny` posted 0 comments, `allow_once` posted exactly 1,
  byte-identical to the draft.
- The three repro scripts still show their findings on 0.1.27 (exit 0 each).
- After the tag, on 16 December, the four findings were filed upstream as issues #1220 to #1223 (all open on that day).
- Label agreement, third and last test run on the same 41 issues: 0.195 after the quote check (0.171 in the first run),
  0.293 as read in both. Target 0.80, not met.
- Daily live sweep, 2026-12-15 (21:23 UTC, before the coverage change): 34 of 403 open threads with a valid reading, 0 write
  requests, USD 0.448406.

### Upgrade from v1.0.0

```sh
git pull && uv sync
```

- The `[sweep]` table in `config/policy.toml` gains `skip_model`, `read_before` and `read_order`. To get the v1.0.0 reading
  order back, set `skip_model = []` and `read_order = "snapshot"`.
- Readings cached by v1.0.0 have no follow-up quote. They still load and are used as before.
- Drafts made with `--out DIR` now land in `DIR/<date>/drafts`. Without `--out` nothing moves.
- If you build on the SDK yourself: write explicit tool requests as `tool <name> <JSON arguments>`, and see
  [`LEARNED.md`](LEARNED.md) "Moving from 0.1.23 to 0.1.27" for what else broke.

## v1.0.0 (18 November 2026)

First tagged release of Follow-Through, built for Cortensor Hackathon #5 on the OpenMinion SDK 0.1.23 (pinned).

Follow-Through reads the issue and pull request threads that changed in a repository, works out who is waiting
on whom, and drafts a neutral follow-up that a person approves before anything is posted. Every number below is
from [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md), which also lists every failure.

### What is in it

- **Read-only GitHub snapshots.** `GET` requests only, with an ETag cache. Any other method fails before the network.
- **One reader subagent per changed thread**, typed output, and a quote check: a date the model relies on must be
  quoted word for word from a real comment, or the thread is counted as unclear.
- **Deterministic follow-up rules** from `config/policy.toml`: follow-up due, take-over allowed, maintainer reply
  pending, ready to verify, no action. The clock can be set with `--now`.
- **Digest** in Markdown, JSON and one self-contained HTML page, in English or Malay.
- **Drafts** of up to 120 words that follow the repository's contributing guide.
- **One write path**, `followthrough post`: stop file, then allow-list, then human approval of the exact body.
- **Reminder ledger:** no second draft until a thread changes.
- `followthrough doctor`, per-turn telemetry, and `followthrough schedule` (a cron proof with no daemon left).
- `followthrough agree`: agreement between the reader and a repository's status labels.
- **Key-free demo:** `demo/run.sh` replays recorded model answers in Docker with no network. Guide:
  [`demo/README.md`](demo/README.md).
- `repro/`: three key-free reproduction scripts for OpenMinion findings.

### Measured

- Approval gate on the project's sandbox repository: `deny` posted 0 comments, `allow_once` posted exactly 1, a stop
  file ended the run with exit code 5.
- Read-only live sweeps of `openminion/openminion`: 225 of 225 GitHub requests per snapshot were `GET`, 0 writes, every
  run under USD 1.00.
- Key-free replay: 83 recorded model exchanges answered, 0 missed.
- Digest page: 24 of 24 browser checks passed in Chromium and WebKit (iPhone 13), light and dark.

### Not met, stated plainly

- A live sweep of all 108 open OpenMinion threads did not finish within 20 minutes on the build host.
- Label agreement was 0.171 after the quote check (0.293 as read), against a target of 0.80.
- At this release the three OpenMinion findings were written up but not yet filed upstream (filed on 16 December as #1220 to #1222, with a fourth as #1223). No fix pull request existed.
- OpenMinion is pinned to 0.1.23. See "Upgrade" below for the feature freeze check.

### Install

```sh
git clone https://github.com/aimanmalib/followthrough && cd followthrough
demo/run.sh        # Docker only, no key
uv sync && uv run followthrough --help
```

## Upgrade

Feature freeze check, 2026-11-21 (ADR 0015): the newest `openminion` release on PyPI was 0.1.23, the version pinned
since the first commit, so the version stays **0.1.23 → 0.1.23** and nothing broke. On that version the offline suite
passed (290 tests), and all three repro scripts still show their findings. The final live sweep and the second H2 test
run are in [`docs/TEST-RESULTS.md`](docs/TEST-RESULTS.md) under "Feature freeze measurement": 0 writes, USD 0.35, the
process ended in 18 min 21 s with 32 of 134 threads read; label agreement 0.204 after the quote check (target 0.80,
not met). From this point source changes are fixes only.
