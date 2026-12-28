"""Run the Triangle Weekend pipeline, stages 1 to 6, in order.

    uv run python run.py                                # full run
    uv run python run.py --use-fixtures                 # skip 1-5, build the site from fixtures/
    uv run python run.py --weekend-start 2026-12-18     # override target weekend (a Friday)
    uv run python run.py --from 3                       # start at stage 3 (reuse earlier output)

Each stage runs as `python -m <module>` in its own process, so every stage stays runnable alone.
A stage whose module does not exist yet (lane not merged) is skipped. A failing stage is logged and
the run continues with the last good files on disk. Exit code is 1 if any stage failed.
"""
import argparse
import importlib.util
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config

# (stage number, label, module). Update module names here as lanes land their code.
STAGES = [
    (1, "gather", "gather.gather"),
    (2, "normalize", "gather.normalize"),
    (3, "shortlist", "rank.shortlist"),
    (4, "enrich", "rank.enrich"),
    (5, "rank", "rank.rank"),
    (5, "list the rest", "rank.more"),
    (6, "build site", "web.build"),
    (6, "build agent files", "agent.build"),
]
WEEKEND_AWARE = {3}  # only rank.shortlist takes --weekend-start; enrich/rank read it from shortlist.json


def default_weekend_start(today: date) -> date:
    """Spec: Saturday/Sunday -> the current weekend; otherwise the coming one."""
    wd = today.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    if wd >= 5:
        return today - timedelta(days=wd - 4)
    return today + timedelta(days=4 - wd)


def friday(s: str) -> date:
    d = date.fromisoformat(s)
    if d.weekday() != 4:
        raise argparse.ArgumentTypeError(f"{s} is a {d:%A}, not a Friday")
    return d


def run_stage(num: int, label: str, module: str, args: argparse.Namespace, env: dict) -> str:
    if importlib.util.find_spec(module) is None:
        print(f"[{num}] {label}: SKIP ({module} not found; lane not merged yet)")
        return "skipped"
    cmd = [sys.executable, "-m", module]
    if num in WEEKEND_AWARE and args.weekend_start:
        cmd += ["--weekend-start", args.weekend_start.isoformat()]
    if module == "agent.build" and args.use_fixtures:
        cmd += ["--data-dir", "fixtures"]
    print(f"[{num}] {label}: {' '.join(cmd[1:])}", flush=True)
    t0 = time.monotonic()
    rc = subprocess.run(cmd, env=env).returncode
    status = "ok" if rc == 0 else f"FAILED (exit {rc})"
    print(f"[{num}] {label}: {status} in {time.monotonic() - t0:.1f}s", flush=True)
    return "ok" if rc == 0 else "failed"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weekend-start", type=friday, help="YYYY-MM-DD, a Friday")
    ap.add_argument("--use-fixtures", action="store_true", help="skip stages 1-5; build from fixtures/")
    ap.add_argument("--from", dest="start", type=int, default=1, choices=range(1, 7), help="first stage to run")
    args = ap.parse_args()

    today = datetime.now(ZoneInfo(config.TIMEZONE)).date()
    weekend = args.weekend_start or default_weekend_start(today)
    data_dir = "fixtures" if args.use_fixtures else "data"
    print(f"{config.SITE_NAME}: today {today}, weekend starting Fri {weekend}, data from {data_dir}/")

    # Also exposed as env vars for stages that prefer them over flags.
    env = {**os.environ, "DW_WEEKEND_START": weekend.isoformat(), "DW_DATA_DIR": data_dir}
    first = 6 if args.use_fixtures else args.start

    results = []
    for num, label, module in STAGES:
        if num < first:
            continue
        results.append((num, label, run_stage(num, label, module, args, env)))

    # Check the data contract after the run.
    files = [f"{data_dir}/{n}" for n in ("events.json", "weekend.json", "plan_ahead.json", "more.json") if os.path.exists(f"{data_dir}/{n}")]
    if files:
        rc = subprocess.run([sys.executable, "validate.py", *files]).returncode
        results.append((0, "validate", "ok" if rc == 0 else "failed"))

    print("\nSummary:")
    for num, label, status in results:
        print(f"  {'[' + str(num) + ']' if num else '   '} {label:<18} {status}")
    return 1 if any(s == "failed" for *_, s in results) else 0


if __name__ == "__main__":
    sys.exit(main())
