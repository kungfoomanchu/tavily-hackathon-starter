"""Stage 3: data/events.json -> data/shortlist.json. No API calls.
Run: uv run python -m rank.shortlist [--weekend-start YYYY-MM-DD] [--use-fixtures]"""
import logging, pathlib, re
from datetime import datetime, timedelta

import config
from gather.area import event_in_triangle, event_town
from rank.common import DATA, TZ, args, collapse_repeats, domain, event_end, in_window, load, parse_dt, save, setup_logging, target_weekend

log = logging.getLogger("rank.shortlist")
SCALE_WORDS = ["festival", "annual", "market", "parade", "stages", "vendors"]
RECURRENCE_POINTS = {"one_off": 3, "annual": 4, "seasonal": 2, "monthly": 1, "weekly": 0, None: 1}
BIG_VENUE = re.compile(r"performing arts|\bdpac\b|carolina theat|fletcher hall|lenovo|martin marietta|koka booth|arena|amphitheat|stadium|coliseum", re.I)
TICKETED_SITES = ("carolinatheatre.org", "dpacnc.com", "lenovocenter.com", "martinmariettacenter.com", "catscradle.com",
                  "boothamphitheatre.com")  # venue sites that sell tickets


# Standing bar and community fixtures: fine to list, rarely worth the cost of research and scoring.
ROUTINE = re.compile(r"karaoke|trivia|open mic|open play|bingo|yoga|run club|dog walk|book club|storytime|board game|chess|open gym"
                     r"|happy hour|food (?:pantry|distribution)|tournament|open jam|vinyl night|fitness|\bjam\b", re.I)


def prescore(e: dict) -> int:
    text = f"{e['title']} {e.get('description') or ''}".lower()
    return (3 * len({domain(u) for u in e["sources"]}) + RECURRENCE_POINTS.get(e.get("recurrence"), 1)
            + 2 * sum(w in text for w in SCALE_WORDS)
            + 2 * bool(BIG_VENUE.search(e["venue"]["name"] or "")) + bool((e.get("cost") or {}).get("min"))
            - 3 * bool(ROUTINE.search(e["title"])))


def looks_ticketed(e: dict) -> bool:
    cost = e.get("cost") or {}
    return bool((e.get("tickets") or {}).get("url") or e.get("commitment") == "plan_ahead"
                or (cost.get("min") or 0) > 0 or cost.get("free") is False
                or BIG_VENUE.search(e["venue"]["name"] or "")
                or any(site in u for u in e["sources"] for site in TICKETED_SITES))


def build(events: list[dict], weekend_start: str | None, now: datetime) -> dict:
    ws, we = target_weekend(weekend_start, now.date())
    horizon = datetime.combine(now.date() + timedelta(days=config.PLAN_AHEAD_DAYS), datetime.max.time(), TZ)
    events = [{**e, "town": event_town(e)} for e in events if event_in_triangle(e) is not False]
    weekend = [e for e in events if in_window(e, ws, we)]
    if not weekend_start:  # live run: drop weekend events that already finished
        weekend = [e for e in weekend if event_end(e) >= now]
    weekend = sorted(collapse_repeats(weekend), key=prescore, reverse=True)[:config.SHORTLIST_SIZE]
    plan = collapse_repeats([e for e in events if looks_ticketed(e) and event_end(e) >= now and parse_dt(e["start"]) <= horizon])
    by_id = {e["id"]: e for e in plan + weekend}
    log.info("weekend %s..%s: %d shortlisted; plan-ahead candidates: %d",
             ws.date(), we.date(), len(weekend), len(plan))
    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "weekend_start": ws.date().isoformat(),
        "weekend_end": we.date().isoformat(),
        "weekend_ids": [e["id"] for e in weekend],
        "plan_ahead_ids": [e["id"] for e in plan],
        "events": list(by_id.values()),
    }


def main(weekend_start: str | None = None, use_fixtures: bool = False) -> dict:
    src = pathlib.Path("fixtures/events.json") if use_fixtures else DATA / "events.json"
    out = build(load(src), weekend_start, datetime.now(TZ))
    save(DATA / "shortlist.json", out)
    return out


if __name__ == "__main__":
    setup_logging()
    a = args("Stage 3: shortlist")
    main(a.weekend_start, a.use_fixtures)
