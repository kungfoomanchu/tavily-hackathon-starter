"""/llms.txt: a plain-text front door for AI agents."""
import config
from agent.common import LISTS, event_url, is_date_only, is_multi_day, parse_dt, site_url


def when(event: dict) -> str:
    start, end = parse_dt(event["start"]), parse_dt(event.get("end"))
    if start is None:
        return "time unknown"
    if is_multi_day(start, end):
        return f"runs {start:%a %b %-d} to {end:%a %b %-d}"
    if is_date_only(start):
        return f"{start:%a %b %-d} (time not listed)"
    return start.strftime("%a %b %-d, %-I:%M %p")


def line(i: int, e: dict, own_page: bool = True) -> str:
    venue = (e.get("venue") or {}).get("name") or "venue unknown"
    status = (e.get("tickets") or {}).get("status") or "unknown"
    parts = [f"{i}. {e['title']} — {when(e)}, {venue}."]
    if e.get("reason"):
        parts.append(e["reason"])
    parts.append(f"Tickets: {status}.")
    parts.append(event_url(e["id"]) if own_page else e["sources"][0])
    return " ".join(parts)


def llms_txt(weekend: dict, plan_ahead: dict, more: dict) -> str:
    out = [
        f"# {config.SITE_NAME}",
        "",
        "> The events in the Triangle, NC this weekend you would regret missing, ranked by evidence of popularity,",
        "> plus ticketed events in the next six weeks that need booking now.",
        "",
        "Coverage: the Triangle, North Carolina (Raleigh, Durham, Chapel Hill, Cary and nearby towns); `town` says which. Times are America/New_York.",
        "Ranking: each event scores 0-100 on six signals (rarity, coverage, track record, scale, other cities, venue) found with Tavily web search and scored by Claude.",
        f"Every signal above zero cites a source URL in `evidence`; events under {config.MIN_SCORE} are not picks, and at most {config.TOP_N} are listed. Everything else found is under 'More this weekend', unscored.",
        "",
        f"Generated: {weekend.get('generated_at') or 'unknown'}",
        f"Weekend: {weekend.get('weekend_start') or '?'} (Friday 17:00) to {weekend.get('weekend_end') or '?'} (Sunday 23:59)",
        "",
        "## Data",
        "",
        f"- [This weekend]({site_url(LISTS['weekend'][1])}): JSON `{{generated_at, weekend_start, weekend_end, events[]}}`, best first. "
        "Each event has id, title, start/end (ISO 8601 with offset), venue {name, address}, description, category, "
        "commitment (show_up | reserve | plan_ahead), tickets {status, url, checked_at}, score {total, ...}, reason, evidence [{claim, url}].",
        f"- [More this weekend]({site_url(LISTS['more'][1])}): same shape without score; every other event found, in date order.",
        f"- [Plan ahead]({site_url(LISTS['plan_ahead'][1])}): same shape; ticketed events, most urgent first.",
        f"- [Weekend calendar feed]({site_url('/weekend.ics')}): iCalendar, subscribable.",
        f"- Event page: {site_url('/event/<id>/')} ; calendar file: {site_url('/event/<id>.ics')}",
        "",
        "## This weekend",
        "",
    ]
    events = weekend.get("events") or []
    out += [line(i, e) for i, e in enumerate(events, 1)] or ["No events met the bar this weekend."]
    out += ["", "## More this weekend (not ranked)", ""]
    out += [line(i, e, own_page=False) for i, e in enumerate(more.get("events") or [], 1)] or ["Nothing else found."]
    out += ["", "## Plan ahead", ""]
    ahead = plan_ahead.get("events") or []
    out += [line(i, e) for i, e in enumerate(ahead, 1)] or ["Nothing ticketed in the next six weeks."]
    return "\n".join(out) + "\n"
