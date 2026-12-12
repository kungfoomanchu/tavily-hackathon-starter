"""Hand-check helper for data/events.json (Lane 1 "Done when").
Prints: per-source counts, target-weekend events, likely duplicates, and 10 random events to verify dates.
Run: uv run python -m gather.spotcheck [--weekend-start YYYY-MM-DD] [--seed N]"""
import argparse, json, pathlib, random, re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config

TZ = ZoneInfo(config.TIMEZONE)


def target_friday(override: str | None) -> date:
    if override:
        return date.fromisoformat(override)
    today = datetime.now(TZ).date()
    wd = today.weekday()  # Mon=0 .. Sun=6
    if wd >= 5:
        return today - timedelta(days=wd - 4)
    return today + timedelta(days=4 - wd)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weekend-start")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    events = json.loads(pathlib.Path("data/events.json").read_text())
    fri = target_friday(a.weekend_start)
    ws = datetime.combine(fri, datetime.min.time(), TZ).replace(hour=17)
    we = datetime.combine(fri + timedelta(days=2), datetime.max.time(), TZ)

    print(f"{len(events)} events")
    print("by source domain:", Counter(re.sub(r"^https?://(www\.)?([^/]+).*", r"\2", s)
                                       for e in events for s in e["sources"]).most_common())

    wk = [e for e in events if ws <= datetime.fromisoformat(e["start"]) <= we]
    print(f"\n== Weekend {fri} → {fri + timedelta(days=2)}: {len(wk)} events ==")
    for e in wk:
        print(f"  {e['start'][:16]}  {e['title'][:60]:60}  @ {e['venue']['name'][:30]}  [{len(e['sources'])} src]")

    print("\n== Possible duplicates (same date, shared title words) ==")
    by_day = defaultdict(list)
    for e in events:
        by_day[e["start"][:10]].append(e)
    words = lambda t: {w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 3}
    for day, es in sorted(by_day.items()):
        for i, x in enumerate(es):
            for y in es[i + 1:]:
                wx, wy = words(x["title"]), words(y["title"])
                if wx and wy and len(wx & wy) / min(len(wx), len(wy)) >= 0.6:
                    print(f"  {day}: {x['title']!r} | {y['title']!r}")

    print("\n== 10 random events: check the date against the source ==")
    for e in random.Random(a.seed).sample(events, min(10, len(events))):
        print(f"  {e['start']}  {e['title'][:60]}\n      {e['sources'][0]}")


if __name__ == "__main__":
    main()
