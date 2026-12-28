"""Lane 3: build the static human site into web/dist/.

Usage:
    python -m web.build                  # data/ if data/weekend.json exists, else fixtures/
    python -m web.build --use-fixtures   # force fixtures/
    python -m web.build --data-dir data --out web/dist

Reads weekend.json, more.json (optional) and plan_ahead.json and writes:
    index.html, plan-ahead/index.html, event/<id>/index.html,
    weekend.json, more.json, plan-ahead.json, style.css

The build overwrites its own files and leaves everything else in the output
folder alone, so Lane 4's .ics, llms.txt and other files survive a rebuild.

JSON-LD: the event template includes "jsonld_head.html" if Lane 4 provides one in
agent/templates/. It is rendered with the same context as the event page
(`event`, `site_name`, `site_url`, `event_url`).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
from gather.area import AREAS, area, event_town  # noqa: E402

WEB = Path(__file__).resolve().parent
SCORE_MAX = {"rarity": 25, "coverage": 25, "track_record": 20, "scale": 15, "other_cities": 10, "venue": 5}
SCORE_LABELS = {
    "rarity": "Rarity", "coverage": "Coverage", "track_record": "Track record",
    "scale": "Scale", "other_cities": "Other cities", "venue": "Venue",
}
COMMITMENT_LABELS = {"show_up": "Just show up", "reserve": "Reserve a spot", "plan_ahead": "Plan ahead"}
TICKET_LABELS = {
    "not_needed": "No tickets needed", "available": "Tickets available", "limited": "Few tickets left",
    "sold_out": "Sold out", "unknown": "Ticket status unknown",
}
CATEGORY_LABELS = {
    "market": "Market", "festival": "Festival", "music": "Music", "theater": "Theater", "film": "Film",
    "food": "Food & drink", "sports": "Sports", "talk": "Talk", "family": "Family", "outdoors": "Outdoors",
    "other": "Arts & more",
}
DEFAULT_DURATION = timedelta(hours=2)  # same default Lane 4 uses for .ics


# ---------- formatting helpers (no %-I: it fails on Windows) ----------

def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def fmt_time(dt: datetime) -> str:
    hour = dt.hour % 12 or 12
    minute = f":{dt.minute:02d}" if dt.minute else ""
    return f"{hour}{minute} {'AM' if dt.hour < 12 else 'PM'}"


def fmt_day(dt: datetime) -> str:
    return f"{dt:%a} {dt:%b} {dt.day}"


def no_time(dt: datetime) -> bool:
    """Lane 1 stores 'date given, no time' as local midnight (T00:00)."""
    return dt.hour == 0 and dt.minute == 0


def fmt_when(event: dict, shown_from: datetime | None = None) -> str:
    start, end = parse_dt(event.get("start")), parse_dt(event.get("end"))
    if not start:
        return "Date unknown"
    if shown_from and end and start.date() < shown_from.date() <= end.date():
        return f"Through {fmt_day(end)}"  # already running: the opening date no longer helps
    others = [fmt_day(d) for d in map(parse_dt, event.get("dates") or []) if d and d.date() != start.date()]
    if others:
        return f"{fmt_when({**event, 'dates': None})}; also {', '.join(dict.fromkeys(others))}"
    if no_time(start):
        if end and end.date() > start.date():
            return f"{fmt_day(start)} – {fmt_day(end)}, time not listed"
        return f"{fmt_day(start)}, time not listed"
    text = f"{fmt_day(start)}, {fmt_time(start)}"
    if end:
        text += f" – {fmt_time(end)}" if end.date() == start.date() else f" – {fmt_day(end)}, {fmt_time(end)}"
    return text


def ends_at(event: dict) -> str | None:
    """When the event's last date is over, for hiding it on a page built earlier. No time listed: end of that day."""
    start, end = parse_dt(event.get("start")), parse_dt(event.get("end"))
    if not start:
        return None
    last = max([d for d in map(parse_dt, event.get("dates") or []) if d], default=start)
    if last > start:
        end = last + (end - start) if end else None
    final = end or last
    if no_time(final):
        return final.replace(hour=23, minute=59, second=59).isoformat()
    return (end or last + DEFAULT_DURATION).isoformat()


def fmt_stamp(value: str | None) -> str:
    dt = parse_dt(value)
    return f"{fmt_day(dt)}, {fmt_time(dt)}" if dt else "unknown"


def fmt_cost(cost: dict | None) -> str | None:
    if not cost:
        return None
    if cost.get("free"):
        return "Free"
    lo, hi = cost.get("min"), cost.get("max")
    if lo is not None and hi is not None:
        return f"${lo:g}" if lo == hi else f"${lo:g}–${hi:g}"
    if lo is not None:
        return f"From ${lo:g}"
    if hi is not None:
        return f"Up to ${hi:g}"
    return None


def venue_text(event: dict) -> str:
    venue = event.get("venue") or {}
    return ", ".join(p for p in (venue.get("name"), venue.get("address")) if p)


def utc_stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def event_url(event: dict) -> str:
    return f"{config.SITE_URL.rstrip('/')}/event/{event['id']}/"


def google_calendar_url(event: dict) -> str | None:
    start = parse_dt(event.get("start"))
    if not start:
        return None
    end = parse_dt(event.get("end"))
    if no_time(start):
        # No time known: an all-day entry (end date is exclusive) beats a fake 12 AM slot.
        last = end.date() if end and end.date() > start.date() else start.date()
        dates = f"{start:%Y%m%d}/{last + timedelta(days=1):%Y%m%d}"
    else:
        dates = f"{utc_stamp(start)}/{utc_stamp(end or start + DEFAULT_DURATION)}"
    details = " ".join(p for p in (event.get("reason"), event_url(event)) if p)
    query = urlencode({
        "action": "TEMPLATE",
        "text": event["title"],
        "dates": dates,
        "details": details,
        "location": venue_text(event),
    })
    return f"https://calendar.google.com/calendar/render?{query}"


def agent_text(event: dict) -> str:
    tickets = event.get("tickets") or {}
    status = TICKET_LABELS.get(tickets.get("status") or "unknown", "Ticket status unknown")
    if tickets.get("checked_at"):
        status += f" (checked {fmt_stamp(tickets['checked_at'])})"
    lines = [
        event["title"],
        f"When: {fmt_when(event)}",
        f"Where: {venue_text(event) or 'unknown'}",
    ]
    if event.get("reason"):
        lines.append(f"Why: {event['reason']}")
    lines.append(f"Tickets: {status}")
    if tickets.get("url"):
        lines.append(f"Buy: {tickets['url']}")
    lines.append(f"Details: {event_url(event)}")
    return "\n".join(lines)


def decorate(event: dict, shown_from: datetime | None = None) -> dict:
    """Add display-only fields. The source event dict is not modified.

    shown_from: for a multi-day event that began earlier, the cover's date chip
    shows this date instead (the weekend's Friday on the weekend page, the build date on
    plan ahead), and its time line reads "Through <last day>".
    """
    tickets = event.get("tickets") or {}
    score = event.get("score") or {}
    start = parse_dt(event.get("start"))
    when = fmt_when(event, shown_from)
    if start and shown_from and start.date() < shown_from.date():
        start = shown_from
    town, venue = event_town(event), (event.get("venue") or {}).get("name") or ""
    category = event.get("category") if event.get("category") in CATEGORY_LABELS else "other"
    return {
        **event,
        "town": town,
        "area": area(town) or "Town not listed",
        "place": f"{venue}, {town}" if town and town.lower() not in venue.lower() else venue,
        "cat": category,
        "cat_label": CATEGORY_LABELS[category],
        "date_month": f"{start:%b}" if start else "",
        "date_day": str(start.day) if start else "",
        "date_weekday": f"{start:%a}" if start else "",
        "when": when,
        "ends_at": ends_at(event),
        "cost_text": fmt_cost(event.get("cost")),
        "venue_text": venue_text(event),
        "commitment_label": COMMITMENT_LABELS.get(event.get("commitment") or ""),
        "ticket_status": tickets.get("status") or "unknown",
        "ticket_label": TICKET_LABELS.get(tickets.get("status") or "unknown"),
        "ticket_checked": fmt_stamp(tickets.get("checked_at")) if tickets.get("checked_at") else None,
        "ticket_url": tickets.get("url"),
        "onsale_text": fmt_stamp(tickets.get("onsale_date")) if tickets.get("onsale_date") else None,
        "gcal_url": google_calendar_url(event),
        "agent_text": agent_text(event),
        "abs_url": event_url(event),
        "score_rows": [
            {"key": k, "label": SCORE_LABELS[k], "value": score.get(k, 0), "max": m}
            for k, m in SCORE_MAX.items()
        ] if score else [],
    }


# ---------- build ----------

def load(path: Path) -> dict:
    if not path.exists():
        print(f"warning: {path} not found; page will be empty", file=sys.stderr)
        return {"generated_at": None, "weekend_start": None, "weekend_end": None, "events": []}
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def weekend_label(data: dict) -> str | None:
    start, end = parse_dt(data.get("weekend_start")), parse_dt(data.get("weekend_end"))
    if not start or not end:
        return None
    if start.month == end.month:
        return f"{start:%B} {start.day}–{end.day}, {end.year}"
    return f"{start:%b} {start.day} – {end:%b} {end.day}, {end.year}"


def by_day(events: list[dict], weekend: dict) -> list[dict]:
    """Group the unscored events under Friday, Saturday and Sunday; a run already open goes under Friday."""
    friday = parse_dt(weekend.get("weekend_start"))
    days: dict = {}
    for e in events:
        start = parse_dt(e["start"])
        shown = friday if friday and start.date() < friday.date() else start
        row = decorate(e, friday)
        row["time"] = row["when"] if row["when"].startswith("Through") else "" if no_time(start) else fmt_time(start)
        row["also"] = ", ".join(dict.fromkeys(f"{d:%a}" for d in map(parse_dt, e.get("dates") or [])
                                              if d and d.date() != start.date()))
        days.setdefault(shown.date(), []).append(row)
    return [{"label": f"{d:%A}, {d:%B} {d.day}", "events": sorted(rows, key=lambda r: (not r["time"], r["start"][11:16]))}
            for d, rows in sorted(days.items())]


def build(data_dir: Path, out: Path) -> None:
    weekend = load(data_dir / "weekend.json")
    plan = load(data_dir / "plan_ahead.json")
    more = load(data_dir / "more.json") if (data_dir / "more.json").exists() else {}
    if more.get("weekend_start") != weekend.get("weekend_start"):  # left over from another weekend
        more = {**weekend, "events": []}

    env = Environment(
        loader=FileSystemLoader([str(WEB / "templates"), str(ROOT / "agent" / "templates")]),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    try:  # Lane 4's JSON-LD partial (agent/templates/jsonld_head.html) calls this global
        from agent.jsonld import jsonld_script
        env.globals["jsonld_script"] = jsonld_script
    except ImportError:
        pass
    more_days = by_day(more["events"], weekend)
    counts = Counter(e["area"] for day in more_days for e in day["events"])
    areas = [(a, counts[a]) for a in [*AREAS, "Town not listed"] if counts[a]]
    common = {"site_name": config.SITE_NAME, "site_url": config.SITE_URL}

    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WEB / "static" / "style.css", out / "style.css")

    weekend_events = [decorate(e, parse_dt(weekend.get("weekend_start"))) for e in weekend.get("events", [])]
    plan_events = [decorate(e, parse_dt(plan.get("generated_at"))) for e in plan.get("events", [])]

    write(out / "index.html", env.get_template("index.html").render(
        **common, root="./", page="weekend", events=weekend_events,
        generated_at=fmt_stamp(weekend.get("generated_at")), generated_iso=weekend.get("generated_at"),
        weekend_label=weekend_label(weekend), weekend_end=weekend.get("weekend_end"),
        more_days=more_days, areas=areas, more_count=len(more["events"]),
    ))
    write(out / "plan-ahead" / "index.html", env.get_template("plan_ahead.html").render(
        **common, root="../", page="plan", events=plan_events,
        generated_at=fmt_stamp(plan.get("generated_at")), generated_iso=plan.get("generated_at"),
        days=config.PLAN_AHEAD_DAYS,
    ))

    # One page per event; an event in both lists keeps its weekend rank.
    pages: dict[str, tuple[dict, int | None, str | None]] = {}
    for e in plan_events:
        pages[e["id"]] = (e, None, plan.get("generated_at"))
    for rank, e in enumerate(weekend_events, 1):
        pages[e["id"]] = (e, rank, weekend.get("generated_at"))
    event_tpl = env.get_template("event.html")
    for event_id, (e, rank, generated) in pages.items():
        write(out / "event" / event_id / "index.html", event_tpl.render(
            **common, root="../../", page="event", event=e, rank=rank,
            event_url=e["abs_url"], generated_at=fmt_stamp(generated), generated_iso=generated,
        ))

    # Data files served as-is.
    write(out / "more.json", json.dumps(more, indent=2, ensure_ascii=False))
    for src, dest in ((data_dir / "weekend.json", "weekend.json"), (data_dir / "plan_ahead.json", "plan-ahead.json")):
        if src.exists():
            shutil.copyfile(src, out / dest)

    print(f"built {out} from {data_dir}: {len(weekend_events)} weekend, "
          f"{len(more['events'])} more, {len(plan_events)} plan-ahead, {len(pages)} event pages")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the static site into web/dist/.")
    parser.add_argument("--use-fixtures", action="store_true", help="read fixtures/ instead of data/")
    parser.add_argument("--data-dir", type=Path, help="folder holding weekend.json and plan_ahead.json")
    parser.add_argument("--out", type=Path, default=WEB / "dist")
    args = parser.parse_args()

    if args.data_dir:
        data_dir = args.data_dir
    elif args.use_fixtures or not (ROOT / "data" / "weekend.json").exists():
        data_dir = ROOT / "fixtures"
    else:
        data_dir = ROOT / "data"
    build(data_dir, args.out)


if __name__ == "__main__":
    main()
