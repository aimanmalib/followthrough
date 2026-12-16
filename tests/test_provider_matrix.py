"""scripts/provider_matrix.py: one probe per building block and provider; BUILDING_BLOCKS.md shows the saved report."""

import importlib.util
import json
import re
import tomllib
from pathlib import Path

from followthrough import config

ROOT = Path(__file__).resolve().parents[1]
PIN = re.search(r'"openminion==([0-9.]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8")).group(1)


def _script():
    spec = importlib.util.spec_from_file_location("provider_matrix", ROOT / "scripts/provider_matrix.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report():
    matrix = config.load("ops")["matrix"]
    return json.loads((ROOT / matrix["file"]).read_text(encoding="utf-8")), matrix


def test_every_configured_block_has_a_probe():
    assert set(config.load("ops")["matrix"]["blocks"]) == set(_script().PROBES)


def test_saved_report_covers_every_provider_and_block_on_the_pinned_sdk():
    report, matrix = _report()
    assert list(report["providers"]) == matrix["providers"]
    assert report["openminion"] == PIN
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", report["date"])
    assert report["command"].startswith("uv run python scripts/provider_matrix.py")
    ran = [cells for cells in report["providers"].values() if cells != "not run"]
    assert ran, "at least one provider must have been run"
    for cells in ran:
        assert set(cells) == set(matrix["blocks"])
        for c in cells.values():
            assert len(c["runs"]) == report["repeats"] and c["passed"] == sum(r["ok"] for r in c["runs"])
            assert all(r["seen"] for r in c["runs"])


def test_building_blocks_shows_the_saved_report_word_for_word():
    report, matrix = _report()
    text = (ROOT / "BUILDING_BLOCKS.md").read_text(encoding="utf-8")
    assert _script().render_table(report, matrix["blocks"]) in text
    assert f"`{report['command']}`" in text and report["date"] in text


def test_a_provider_that_was_not_run_reads_not_tested():
    blocks = {"closure_judge": "Closure judge"}
    runs = [{"ok": True, "seen": "run_state completed"}, {"ok": False, "seen": "run_state unverified"}]
    report = {"providers": {"echo": {"closure_judge": {"passed": 1, "runs": runs}}, "anthropic": "not run"}}
    table = _script().render_table(report, blocks)
    assert table.splitlines()[-1] == ("| Closure judge | 1 of 2 passed; failed: run_state unverified "
                                      "| not tested |")


def test_scripted_endpoint_calls_the_offered_tool_once_then_replies():
    script = _script()
    first = script.scripted({"tools": [{"name": "post_note"}], "messages": [{"role": "user", "content": "x"}]})
    assert first[0]["type"] == "tool_use" and first[0]["input"] == script.NOTE
    done = script.scripted({"tools": [{"name": "post_note"}], "messages": [
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu_note", "content": "posted"}]}]})
    assert done == [{"type": "text", "text": "done"}]


def test_echo_provider_reaches_the_approval_callback_but_never_calls_a_tool_itself(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    script = _script()
    matrix = tomllib.loads((ROOT / "config/ops.toml").read_text(encoding="utf-8"))["matrix"]
    with script.home("echo") as path:
        run = script.Runner(path, matrix, None, "echo")
        approved, seen = script.probe_approval(run)
        called, _ = script.probe_typed_arguments(run)
    assert approved, seen
    assert not called
