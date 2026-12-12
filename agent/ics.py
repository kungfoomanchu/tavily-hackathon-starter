"""iCalendar output: one .ics per event and a subscribable weekend feed.

Written by hand (RFC 5545) so the build needs no extra dependency.
Times use TZID=America/New_York with an embedded VTIMEZONE so calendar apps show local time.
"""
from datetime import datetime, timedelta, timezone

import config
from agent.common import TZ, event_url, is_date_only, is_multi_day, parse_dt, site_domain

VTIMEZONE_NY = [
    "BEGIN:VTIMEZONE",
    "TZID:America/New_York",
    "BEGIN:DAYLIGHT",
    "TZOFFSETFROM:-0500",
    "TZOFFSETTO:-0400",
    "TZNAME:EDT",
    "DTSTART:19700308T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU",
    "END:DAYLIGHT",
    "BEGIN:STANDARD",
    "TZOFFSETFROM:-0400",
    "TZOFFSETTO:-0500",
    "TZNAME:EST",
    "DTSTART:19701101T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU",
    "END:STANDARD",
    "END:VTIMEZONE",
]
assert config.TIMEZONE == "America/New_York", "VTIMEZONE_NY must match config.TIMEZONE"


def escape(text: str) -> str:
    """Escape a TEXT value (RFC 5545 3.3.11)."""
    return (
        text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
        .replace("\r\n", "\\n").replace("\n", "\\n")
    )


def fold(line: str) -> str:
    """Fold to 75 octets per line without splitting a UTF-8 character."""
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        limit = 75 if not out else 74  # continuation lines start with a space
        if size + n > limit:
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += n
    out.append(cur)
    return "\r\n ".join(out)


def local_stamp(dt: datetime) -> str:
    return dt.astimezone(TZ).strftime("%Y%m%dT%H%M%S")


def utc_stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def location(event: dict) -> str:
    venue = event.get("venue") or {}
    return ", ".join(p for p in (venue.get("name"), venue.get("address")) if p)


def when_lines(start: datetime, end: datetime | None) -> list[str]:
    """DTSTART/DTEND. Date-only and multi-day events become all-day so calendars show a
    banner, not a fake 12 AM slot or a weeks-long timed block. DTEND of an all-day event
    is exclusive, so a run ending on Dec 20 gets DTEND Dec 21."""
    if is_date_only(start) or is_multi_day(start, end):
        last = (end or start).date()
        if end is not None and is_date_only(end) and end.date() > start.date():
            last = end.date()  # "through Dec 20" written as Dec 20 00:00: keep Dec 20
        return [f"DTSTART;VALUE=DATE:{start:%Y%m%d}", f"DTEND;VALUE=DATE:{last + timedelta(days=1):%Y%m%d}"]
    end = end or start + timedelta(hours=2)  # spec: default start + 2h
    return [f"DTSTART;TZID={config.TIMEZONE}:{local_stamp(start)}", f"DTEND;TZID={config.TIMEZONE}:{local_stamp(end)}"]


def vevent(event: dict, dtstamp: datetime) -> list[str]:
    start = parse_dt(event["start"])
    end = parse_dt(event.get("end"))
    url = event_url(event["id"])
    desc = "\n\n".join(p for p in (event.get("reason"), url) if p)
    lines = [
        "BEGIN:VEVENT",
        f"UID:{event['id']}@{site_domain()}",
        f"DTSTAMP:{utc_stamp(dtstamp)}",
        *when_lines(start, end),
        f"SUMMARY:{escape(event['title'])}",
    ]
    if loc := location(event):
        lines.append(f"LOCATION:{escape(loc)}")
    lines += [f"DESCRIPTION:{escape(desc)}", f"URL:{url}", "END:VEVENT"]
    return lines


def calendar(events: list[dict], generated_at: str | None, name: str | None = None) -> str:
    dtstamp = parse_dt(generated_at) or datetime.now(timezone.utc)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:-//{escape(config.SITE_NAME)}//{site_domain()}//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    if name:  # subscription feed hints
        lines += [
            f"X-WR-CALNAME:{escape(name)}",
            f"X-WR-TIMEZONE:{config.TIMEZONE}",
            "REFRESH-INTERVAL;VALUE=DURATION:PT6H",
            "X-PUBLISHED-TTL:PT6H",
        ]
    lines += VTIMEZONE_NY
    for e in events:
        lines += vevent(e, dtstamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(l) for l in lines) + "\r\n"


def event_ics(event: dict, generated_at: str | None) -> str:
    return calendar([event], generated_at)


def weekend_ics(weekend: dict) -> str:
    return calendar(weekend.get("events", []), weekend.get("generated_at"), name=f"{config.SITE_NAME}: top picks")
