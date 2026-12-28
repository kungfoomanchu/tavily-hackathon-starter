"""Triangle on the Cheap's daily calendar. Its day pages have a fixed layout, so code reads them, not Claude.

A listing is a heading or a table row:
    ### [Title](url)
    5:30 pm to 9:30 pm | **FREE** | Durham Central Park
"""
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config
from gather.area import in_durham

TZ = ZoneInfo(config.TIMEZONE)
DAY_URL = "https://triangleonthecheap.com/events/view-date/{:%m-%d-%Y}"  # with a trailing slash, some days fail to load
DAY = re.compile(r"^## (?:Today: |Tomorrow: )?\w+day, (\w+ \d{1,2}, \d{4})\s*$")
HEADING = re.compile(r"^### \[(.+)\]\((https?://[^)\s]+)\)\s*$")
ROW = re.compile(r"^\| \[(.+)\]\((https?://[^)\s]+)\) \|(.*)\|\s*$")
CLOCK = re.compile(r"(\d{1,2}):(\d{2}) ([ap])m", re.I)
MONEY = re.compile(r"^\$(\d+(?:\.\d+)?)(?:-\$?(\d+(?:\.\d+)?))?$")


def day_urls(friday: date) -> list[str]:
    return [DAY_URL.format(friday + timedelta(days=i)) for i in range(3)]


def _listing(day: date, title: str, url: str, cells: list[str]) -> dict:
    cells = [c.strip().strip("*") for c in cells]
    midnight = datetime(day.year, day.month, day.day, tzinfo=TZ)
    times, free, low, high, venue = [], None, None, None, None
    for c in cells:
        if found := CLOCK.findall(c):
            times = [midnight.replace(hour=int(h) % 12 + (12 if p.lower() == "p" else 0), minute=int(m)) for h, m, p in found]
        elif c.upper() == "FREE":
            free = True
        elif m := MONEY.match(c):
            low, high = float(m[1]), float(m[2] or m[1])
            free = high == 0
        elif c and c not in ("All Day", "Discounted"):
            venue = c
    start = times[0] if times else midnight
    end = times[1] if len(times) > 1 else None
    if end and end < start:  # runs past midnight
        end += timedelta(days=1)
    return {"title": title.strip(), "start": start.isoformat(), "end": end and end.isoformat(), "all_day": not times,
            "venue_name": venue, "event_url": url, "free": free, "price_min": low, "price_max": high}


def parse(markdown: str) -> list[dict]:
    """Every listing on the page, in the shape gather.normalize.to_event reads."""
    out, day, pending = [], None, None
    for line in markdown.splitlines():
        if line.startswith("## "):
            m = DAY.match(line)
            day, pending = (datetime.strptime(m[1], "%B %d, %Y").date() if m else None), None
        elif day is None:
            continue
        elif m := HEADING.match(line):
            pending = (m[1], m[2])
        elif m := ROW.match(line):
            out.append(_listing(day, m[1], m[2], m[3].split("|")))
        elif pending and line.strip():
            out.append(_listing(day, *pending, line.split("|")))
            pending = None
    return out


def durham_only(listings: list[dict]) -> list[dict]:
    """The calendar covers the whole Triangle and names the town, so a venue it does not place in Durham is dropped."""
    return [e for e in listings if in_durham(e["venue_name"])]
