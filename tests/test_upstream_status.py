"""The Upstream section says where each OpenMinion finding stands, in both readmes, and never claims more than is true."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/openminion/openminion"
SECTIONS = {"README.md": "## Upstream", "README.ms.md": "## Huluan"}
COUNT = {"README.md": r"(\d+) issues \(.*?\) and (\d+) fix pull requests",
         "README.ms.md": r"(\d+) isu \(.*?\) dan (\d+) pull request pembaikan"}
BUG = ("Bug:", "Pepijat:")
STALE = ("No upstream fix pull request exists yet", "Tiada pull request pembaikan di huluan lagi",
         "not opened yet", "belum dibuka", "0 pull requests", "0 pull request")
STATE_DOCS = ("README.md", "README.ms.md", "STATUS.md", "JUDGES.md", "LEARNED.md", "BUILDING_BLOCKS.md", "repro/README.md")


def _section(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    start = text.index(SECTIONS[name])
    end = text.find("\n## ", start + 1)
    return text[start:end if end != -1 else None]


def _rows(name):
    rows = []
    for line in _section(name).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 5 and f"{REPO}/issues/" in cells[2]:
            rows.append(cells)
    return rows


def _numbers(cell, kind):
    return re.findall(rf"\[#(\d+)\]\({re.escape(REPO)}/{kind}/\1\)", cell)


def test_every_bug_names_its_fix_pull_request_and_never_says_fixed():
    for name in SECTIONS:
        rows = _rows(name)
        assert rows, name
        for finding, _, issue, fix, status in rows:
            pulls = _numbers(fix, "pull")
            if finding.startswith(BUG):
                assert len(pulls) == 1, (name, finding, fix)
            if pulls:  # open pull requests are proposals; "fixed" waits for a merge
                assert re.search(r"\bproposed in\b|\bdicadangkan dalam\b", fix), (name, fix)
            assert not re.search(r"\bfixed\b|\bdibaiki\b", fix + status, re.I), (name, fix, status)


def test_the_counted_sentence_matches_the_table_and_both_readmes_agree():
    seen = {}
    for name in SECTIONS:
        rows = _rows(name)
        issues = {_numbers(issue, "issues")[0] for _, _, issue, _, _ in rows}
        pulls = {n for _, _, _, fix, _ in rows for n in _numbers(fix, "pull")}
        match = re.search(COUNT[name], _section(name), re.S)
        assert match, name
        assert (int(match[1]), int(match[2])) == (len(issues), len(pulls)), name
        seen[name] = (issues, pulls)
    assert seen["README.md"] == seen["README.ms.md"]


def test_no_document_still_says_no_fix_pull_request_was_opened():
    for name in STATE_DOCS:
        text = (ROOT / name).read_text(encoding="utf-8")
        for phrase in STALE:
            assert phrase not in text, (name, phrase)
