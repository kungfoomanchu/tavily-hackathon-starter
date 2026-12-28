"""Lane 4 build: write .ics files and llms.txt into web/dist/.

    uv run python -m agent.build                      # data/ if present, else fixtures/
    uv run python -m agent.build --data-dir fixtures
Run after `python -m web.build`, in case that step clears web/dist/.
"""
import argparse
import logging
import pathlib

from agent import ics, llms
from agent.common import ROOT, load_list, log, resolve_data_dir


def write(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")  # keep the CRLF that .ics needs


def build(data_dir: str | None = None, out: str = "web/dist") -> int:
    src = resolve_data_dir(data_dir)
    dist = (ROOT / out).resolve()
    weekend = load_list(src, "weekend")
    plan_ahead = load_list(src, "plan_ahead")
    more = load_list(src, "more")
    if more["weekend_start"] != weekend["weekend_start"]:  # left over from another weekend
        more = {**weekend, "events": []}

    # one .ics per event on either page (both pages show an "Add to calendar" button)
    seen, failed = set(), 0
    for lst in (weekend, plan_ahead):
        for e in lst.get("events", []):
            if e.get("id") in seen:
                continue
            try:
                write(dist / "event" / f"{e['id']}.ics", ics.event_ics(e, lst.get("generated_at")))
                seen.add(e["id"])
            except Exception as err:  # spec: log and skip, never crash
                failed += 1
                log.error("skip .ics for %s: %s", e.get("id"), err)

    write(dist / "weekend.ics", ics.weekend_ics(weekend))
    write(dist / "llms.txt", llms.llms_txt(weekend, plan_ahead, more))
    log.info("agent build from %s -> %s: %d event .ics, weekend.ics (%d events), llms.txt",
             src.relative_to(ROOT), dist.relative_to(ROOT), len(seen), len(weekend.get("events", [])))
    return failed


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", help="folder holding weekend.json and plan_ahead.json (default: data/, else fixtures/)")
    ap.add_argument("--out", default="web/dist")
    raise SystemExit(1 if build(**vars(ap.parse_args())) else 0)
