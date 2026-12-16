"""Run each OpenMinion building block that Follow-Through relies on once per provider, and write the cells.

Usage: uv run python scripts/provider_matrix.py [--live] [--out FILE]

Providers come from config/ops.toml [matrix]:
- `echo`: OpenMinion's built-in local provider (replies with the input, never calls a tool), no network.
- `anthropic-local`: the built-in `anthropic` adapter with `base_url` pointed at a scripted Messages endpoint
  on 127.0.0.1 (repro/fake_messages.py). It proves the adapter and runtime path, not model behaviour.
- `anthropic`: the real API with the reader model. Only with --live and the model key in the environment;
  the spend is booked in the budget ledger (config/budget.toml).
A provider that is not run is written as "not run". Each cell holds the probe, the outcome and what was seen.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from openminion import (
    Agent,
    AgentOutputValidationError,
    APIRuntime,
    ProviderError,
    subagent,
    tool,
)
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config
from pydantic import BaseModel

from followthrough import config
from followthrough.spend import Spend

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "repro"))

from fake_messages import FakeMessages, text_reply, tool_results

READING = {"number": "7", "kind": "defect", "quote": "it fails on save"}  # number sent as text: tests coercion
NOTE = {"repo": "example/sandbox", "number": 3, "body": "A fix is due on 2026-12-20."}
PICK = {"number": 7, "waiting_on": "maintainer"}


class Pick(BaseModel):
    number: int
    waiting_on: Literal["maintainer", "author"]


def scripted(body: dict[str, Any]) -> list[dict[str, Any]]:
    """What the scripted endpoint answers: the tool the probe offers, once, then a plain reply."""
    offered = {t.get("name") for t in body.get("tools", [])}
    if not tool_results(body):
        if "record_reading" in offered:
            return [{"type": "tool_use", "id": "tu_read", "name": "record_reading", "input": READING}]
        if "post_note" in offered:
            return [{"type": "tool_use", "id": "tu_note", "name": "post_note", "input": NOTE}]
    if "JSON object" in json.dumps(body.get("messages", [])[-1:]):
        return text_reply(json.dumps(PICK))(body)
    return text_reply("done")(body)


@contextmanager
def home(provider: str, model: str | None = None, base_url: str | None = None) -> Iterator[str]:
    """A throw-away OpenMinion home whose one profile uses `provider`; deleted on exit."""
    root = Path(tempfile.mkdtemp(prefix="om-matrix-"))
    try:
        path = root / "agents.json"
        cfg = OpenMinionConfig()
        cfg.agents = {"matrix": AgentProfileConfig(name="matrix", provider=provider, default_channel="console")}
        cfg.default_agent = "matrix"
        cfg.storage.path = str(root / "openminion.db")
        save_config(cfg, str(path), home_root=root)
        data = json.loads(path.read_text(encoding="utf-8"))
        settings = data.setdefault("providers", {}).setdefault(provider, {})
        if model:
            settings["model"] = model
        if base_url:
            settings["base_url"] = base_url
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        yield str(path)
    finally:
        shutil.rmtree(root, ignore_errors=True)


class Runner:
    """Runs one turn in a fresh runtime and books the spend when the provider is billed."""

    def __init__(self, config_path: str, matrix: dict[str, Any], spend: Spend | None, model: str) -> None:
        self.config_path, self.spend, self.model = config_path, spend, model
        self.timeout_s = float(matrix["timeout_s"])
        self.freshness_marks = list(matrix["freshness_marks"])

    def turn(self, message: str, tools: list[Any], approval: Callable[..., bool] | None = None,
             output_type: type[BaseModel] | None = None) -> Any:
        held = self.spend.hold() if self.spend else 0.0
        runtime = APIRuntime.from_config_path(self.config_path, logging_mode="interactive")
        try:
            parent: Agent[Any, Any] = Agent(runtime=runtime, name="matrix", tools=[] if output_type else tools)
            agent = subagent(parent, name="matrix-typed", tools=tools, output_type=output_type) if output_type else parent
            result = agent.run(message, approval_callback=approval, timeout_seconds=self.timeout_s)
        except Exception:
            if self.spend:
                self.spend.forfeit(held, self.model)
            raise
        finally:
            runtime.close()
        if self.spend:
            self.spend.settle(held, self.model, result.stats, len(message), len(result.text or ""))
        return result


def probe_typed_arguments(run: Runner) -> tuple[bool, str]:
    seen: list[dict[str, Any]] = []

    @tool(name="record_reading", min_scope="READ_ONLY", idempotent=True, description="Record one reading.")
    def record_reading(number: int, kind: Literal["defect", "question"], quote: str) -> str:
        """Record one reading."""
        seen.append({"number": number, "kind": kind, "quote": quote})
        return "recorded"

    result = run.turn("Call record_reading once with number 7, kind defect and quote 'it fails on save'. "
                      "Then reply done.", [record_reading])
    ok = len(seen) == 1 and seen[0]["number"] == 7 and isinstance(seen[0]["number"], int)
    kind = type(seen[0]["number"]).__name__ if seen else "-"
    return ok, f"handler calls {len(seen)}, number arrived as {kind}, run_state {result.run_state}"


def _note_tool(seen: list[dict[str, Any]]) -> Any:
    @tool(name="post_note", dangerous=True, min_scope="WRITE_SAFE", description="Post one approved note.")
    def post_note(repo: str, number: int, body: str) -> str:
        """Post one approved note."""
        seen.append({"repo": repo, "number": number, "body": body})
        return "posted"
    return post_note


def probe_approval(run: Runner) -> tuple[bool, str]:
    """The publisher path: an explicit tool request (`tool <name> <JSON>`), denied once, then allowed once."""
    counts = []
    asked: list[dict[str, Any]] = []
    for allow in (False, True):
        seen: list[dict[str, Any]] = []

        def decide(_name: str, args: dict[str, Any], _id: str, allow: bool = allow) -> bool:
            asked.append(dict(args))
            return allow

        run.turn(f"tool post_note {json.dumps(NOTE)}", [_note_tool(seen)], approval=decide)
        counts.append(len(seen))
    exact = bool(asked) and all(a == NOTE for a in asked)
    ok = counts == [0, 1] and len(asked) == 2 and exact
    return ok, (f"deny -> {counts[0]} calls, allow once -> {counts[1]} calls, callback asked {len(asked)}x, "
                f"arguments exact: {'yes' if exact else 'no'}")


def probe_freshness(run: Runner) -> tuple[bool, str]:
    """A plain request with a date in the payload: does the dangerous tool reach the approval callback?"""
    seen: list[dict[str, Any]] = []
    asked: list[str] = []

    def decide(name: str, _args: dict[str, Any], _id: str) -> bool:
        asked.append(name)
        return True

    result = run.turn(f"Call post_note with repo {NOTE['repo']}, number {NOTE['number']} and body "
                      f"'{NOTE['body']}'. Then reply done.", [_note_tool(seen)], approval=decide)
    canned = any(mark in (result.text or "") for mark in run.freshness_marks)
    return bool(asked), (f"approval asked {len(asked)}x, handler calls {len(seen)}, "
                         f"runtime answered itself: {'yes' if canned else 'no'}, run_state {result.run_state}")


def probe_typed_output(run: Runner) -> tuple[bool, str]:
    message = f"Reply with only this JSON object and nothing else: {json.dumps(PICK)}"
    try:
        result = run.turn(message, [], output_type=Pick)
    except (AgentOutputValidationError, ProviderError, RuntimeError, TimeoutError) as exc:  # the outcome measured
        return False, f"{type(exc).__name__}"
    out = result.output
    ok = isinstance(out, Pick) and out.model_dump() == PICK
    return ok, f"output {type(out).__name__}, run_state {result.run_state}"


def probe_closure(run: Runner) -> tuple[bool, str]:
    result = run.turn("Reply with the single word done.", [])
    return result.run_state == "completed", f"run_state {result.run_state}, reply {len(result.text or '')} chars"


PROBES: dict[str, Callable[[Runner], tuple[bool, str]]] = {
    "typed_tool_arguments": probe_typed_arguments,
    "dangerous_tool_approval": probe_approval,
    "freshness_classifier": probe_freshness,
    "typed_output": probe_typed_output,
    "closure_judge": probe_closure,
}


def run_provider(name: str, matrix: dict[str, Any], spend: Spend | None, model: str) -> dict[str, dict[str, Any]]:
    """Every probe `repeats` times, interleaved (all blocks, then all again), because a live model varies."""
    fake = FakeMessages(scripted) if name == "anthropic-local" else None
    provider = "echo" if name == "echo" else "anthropic"
    runs: dict[str, list[dict[str, Any]]] = {block: [] for block in PROBES}
    try:
        with home(provider, model=None if name == "echo" else model,
                  base_url=fake.base_url if fake else None) as path:
            run = Runner(path, matrix, spend, model)
            for _ in range(int(matrix["repeats"])):
                for block, probe in PROBES.items():
                    try:
                        ok, seen = probe(run)
                    except Exception as exc:  # noqa: BLE001 -- one failing probe must not hide the others
                        ok, seen = False, f"error {type(exc).__name__}"
                    runs[block].append({"ok": ok, "seen": seen})
    finally:
        if fake:
            fake.close()
    return {block: {"passed": sum(r["ok"] for r in rs), "runs": rs} for block, rs in runs.items()}


def cell(result: dict[str, Any]) -> str:
    """"2 of 3 passed; failed: <what the first failing run saw>", or the first run when all agree."""
    runs = result["runs"]
    failed = [r["seen"] for r in runs if not r["ok"]]
    note = f"failed: {failed[0]}" if failed and len(failed) < len(runs) else runs[0]["seen"]
    return f"{result['passed']} of {len(runs)} passed; {note}"


def render_table(report: dict[str, Any], blocks: dict[str, str]) -> str:
    """The BUILDING_BLOCKS.md provider matrix: one row per block, one column per provider, from the report."""
    names = list(report["providers"])
    lines = ["| Block | " + " | ".join(f"`{n}`" for n in names) + " |", "|---|" + "---|" * len(names)]
    for key, label in blocks.items():
        cells = [("not tested" if isinstance(report["providers"][n], str) else cell(report["providers"][n][key]))
                 for n in names]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="also run the billed provider (needs the model key)")
    parser.add_argument("--out", default=None)
    parser.add_argument("--table", metavar="REPORT", help="print the markdown table for a saved report and exit")
    args = parser.parse_args()
    ops, models = config.load("ops"), config.load("models")
    matrix = ops["matrix"]
    if args.table:
        print(render_table(json.loads((ROOT / args.table).read_text(encoding="utf-8")), matrix["blocks"]))
        return 0
    model = models["profiles"]["reader"]["model"]
    import openminion
    report: dict[str, Any] = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "openminion": getattr(openminion, "__version__", "unknown"),
        "model": model,
        "command": "uv run python scripts/provider_matrix.py" + (" --live" if args.live else ""),
        "repeats": int(matrix["repeats"]),
        "providers": {},
        "usd": 0.0,
    }
    spend = None
    if set(matrix["blocks"]) != set(PROBES):
        print("config/ops.toml [matrix.blocks] must name every probe", file=sys.stderr)
        return 2
    for name in matrix["providers"]:
        billed = name == matrix["live_provider"]
        if billed and not (args.live and os.environ.get(models["key_env"])):
            report["providers"][name] = "not run"
            continue
        if billed:
            spend = Spend(ROOT, "matrix-" + datetime.now(UTC).strftime("%Y%m%dT%H%MZ"))
        elif name != "echo":
            os.environ.setdefault(models["key_env"], matrix["placeholder_key"])  # the local endpoint ignores it
        report["providers"][name] = run_provider(name, matrix, spend if billed else None, model)
    if spend:
        report["usd"] = round(spend.sweep_usd, 6)
    out = ROOT / (args.out or matrix["file"])
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
