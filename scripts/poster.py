"""Make the demo video poster from the digest of a real live sweep (ADR 0023).

Host tool, not a project dependency: needs Playwright (WebKit) and Pillow.
    python3 scripts/poster.py OUT_DIR
OUT_DIR is the folder of one live sweep (digest.html + metrics.json, written by `followthrough sweep`). The script
refuses a fixture sweep and a sweep whose start time is not config/pages.toml [landing] video_poster_run, photographs
the first screen of that digest in the scheme and viewport of [shots.poster], and writes the WebP named by
video_poster (video_poster_width x video_poster_height, no larger than [shots.poster] max_kb). The live digest holds
thread numbers, dates and counts only, so the poster carries no text from the threads.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import shots


def check_sweep(out_dir: Path, land: dict) -> Path:
    """The digest of `out_dir`, after checking that it is the live sweep named in the config."""
    metrics = json.loads((out_dir / "metrics.json").read_text(encoding="utf-8"))
    if metrics.get("mode") != "live":
        raise SystemExit(f"{out_dir}: not a live sweep (mode {metrics.get('mode')!r})")
    if metrics.get("started_at") != land["video_poster_run"]:
        raise SystemExit(f"{out_dir}: sweep started {metrics.get('started_at')}, config names {land['video_poster_run']}")
    return out_dir / "digest.html"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    cfg = shots.load_config()
    land, capture = cfg["landing"], cfg["shots"]["poster"]
    digest = check_sweep(Path(argv[0]).resolve(), land)
    with sync_playwright() as p:
        browser = p.webkit.launch()
        try:
            context = browser.new_context(**shots.context_args(p, capture, capture["scheme"]))
            page = context.new_page()
            page.goto(digest.as_uri(), wait_until="load")
            page.evaluate(shots.SETTLE_JS)
            png = page.screenshot()
            context.close()
        finally:
            browser.close()
    size = (land["video_poster_width"], land["video_poster_height"])
    target = ROOT / land["source_dir"] / land["video_poster"]
    target.write_bytes(shots.webp(png, size, cfg["shots"]["quality"], capture["max_kb"]))
    print(f"{target.relative_to(ROOT)}  {target.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
