"""Concurrent first turns on a fresh SQLite home race on its schema migrations.

Two cases, each on a fresh home and repeated `ROUNDS` times:
- one runtime: `WORKERS` threads run their FIRST turn at once on one new `APIRuntime`;
- several runtimes: `WORKERS` threads each build an `APIRuntime` on the same new SQLite file at once.
Control: the same turns after one sequential warm-up turn (and runtimes built one after another).

The local model answers every request at once; no key, only 127.0.0.1.
Run from the repository root: `uv run python repro/concurrent-first-turns-race-on-migrations/repro.py`
Exit 0 = a race still fails at least one case while the control is clean; 1 = no failure seen (fixed upstream,
or not hit in these rounds); 2 = the control failed.
"""

import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openminion import Agent, APIRuntime  # noqa: E402

from fake_messages import FakeMessages, Home, text_reply  # noqa: E402

WORKERS = 4
ROUNDS = 3


def short(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:90]}"


def run_turn(agent: Agent, session_id: str) -> str:
    try:
        result = agent.run("Say done.", session_id=session_id, timeout_seconds=120)
        return result.run_state
    except Exception as exc:  # noqa: BLE001 - the error text is the finding
        return short(exc)


def one_runtime(warm_up: bool) -> Counter:
    fake = FakeMessages(text_reply("done"))
    try:
        with Home(fake.base_url) as config_path:
            runtime = APIRuntime.from_config_path(config_path, logging_mode="interactive")
            try:
                agents = [Agent(runtime=runtime, name=f"worker-{i}") for i in range(WORKERS)]
                if warm_up:
                    run_turn(agents[0], "warm-up")
                with ThreadPoolExecutor(WORKERS) as pool:
                    return Counter(pool.map(lambda ia: run_turn(ia[1], f"s-{ia[0]}"), enumerate(agents)))
            finally:
                runtime.close()
    finally:
        fake.close()


def many_runtimes(sequential: bool) -> Counter:
    fake = FakeMessages(text_reply("done"))
    lock = threading.Lock()
    try:
        with Home(fake.base_url) as config_path:
            def build_and_run(i: int) -> str:
                try:
                    if sequential:
                        with lock:
                            runtime = APIRuntime.from_config_path(config_path, logging_mode="interactive")
                    else:
                        runtime = APIRuntime.from_config_path(config_path, logging_mode="interactive")
                except Exception as exc:  # noqa: BLE001
                    return "build: " + short(exc)
                try:
                    return run_turn(Agent(runtime=runtime, name=f"worker-{i}"), f"s-{i}")
                finally:
                    runtime.close()
            with ThreadPoolExecutor(WORKERS) as pool:
                return Counter(pool.map(build_and_run, range(WORKERS)))
    finally:
        fake.close()


def main() -> int:
    cases = (("one runtime, concurrent first turns", lambda: one_runtime(warm_up=False), False),
             ("one runtime, warm-up turn first (control)", lambda: one_runtime(warm_up=True), True),
             ("several runtimes built at once on one file", lambda: many_runtimes(sequential=False), False),
             ("several runtimes built one after another (control)", lambda: many_runtimes(sequential=True), True))
    raced = control_failed = False
    for label, case, is_control in cases:
        total = Counter()
        for _ in range(ROUNDS):
            total.update(case())
        failed = sum(n for state, n in total.items() if state != "completed")
        print(f"[{label}] {ROUNDS} rounds x {WORKERS} turns: {dict(total)}")
        if is_control and failed:
            control_failed = True
        elif failed:
            raced = True
    if control_failed:
        return 2
    return 0 if raced else 1


if __name__ == "__main__":
    sys.exit(main())
