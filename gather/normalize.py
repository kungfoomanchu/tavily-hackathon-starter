"""Stage 2: data/raw_pages.json -> data/events.json (Claude extraction + dedup).
Run: uv run python -m gather.normalize"""
import asyncio, json, logging, os, pathlib, re
from collections import defaultdict
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

from anthropic import AsyncAnthropic
from dotenv import load_dotenv

import config
from gather import cache

log = logging.getLogger("normalize")
TZ = ZoneInfo(config.TIMEZONE)
RAW = pathlib.Path("data/raw_pages.json")
OUT = pathlib.Path("data/events.json")
MAX_CHARS = 60_000
CONCURRENCY = 8

CATS = ["market", "festival", "music", "theater", "film", "food", "sports", "talk", "family", "outdoors", "other"]
EVENT_PROPS = {
    "title": {"type": "string"},
    "start": {"type": "string", "description": "ISO 8601 with America/New_York offset, e.g. 2026-12-12T19:30:00-05:00. If no time is given use T00:00:00 and set all_day true."},
    "end": {"type": ["string", "null"]},
    "all_day": {"type": "boolean"},
    "venue_name": {"type": ["string", "null"]},
    "venue_address": {"type": ["string", "null"]},
    "description": {"type": ["string", "null"], "description": "Two plain sentences from the page. No hype."},
    "event_url": {"type": ["string", "null"], "description": "Link to the event's own page if the page gives one."},
    "category": {"enum": CATS + [None]},
    "free": {"type": ["boolean", "null"]},
    "price_min": {"type": ["number", "null"]},
    "price_max": {"type": ["number", "null"]},
    "ticket_url": {"type": ["string", "null"]},
    "recurrence": {"enum": ["one_off", "annual", "seasonal", "monthly", "weekly", None]},
}
TOOL = {
    "name": "record_events",
    "description": "Record every event listed on the page.",
    "input_schema": {"type": "object", "required": ["events"], "properties": {"events": {"type": "array", "items": {
        "type": "object", "required": ["title", "start"], "properties": EVENT_PROPS}}}},
}
PROMPT = """Today is {today} ({weekday}). Timezone: America/New_York.
Extract every event on this page that has an explicit date. Page URL: {url}

Rules:
- Pages often omit the year: pick the next occurrence on or after today, unless the page says otherwise.
- An event on several dates becomes one entry per date. Several times on one date: one entry, earliest start.
- Never guess. If the page does not state a field, use null. Skip events with no date.
- category, free, prices, recurrence: fill only when the page states them plainly ("annual", "8th", "free", "$25").

<page>
{markdown}
</page>"""

DEDUP_TOOL = {
    "name": "group_duplicates",
    "description": "Group entries that describe the same real-world event.",
    "input_schema": {"type": "object", "required": ["groups"], "properties": {"groups": {
        "type": "array", "items": {"type": "array", "items": {"type": "integer"}},
        "description": "Each inner list holds indexes of entries that are the same event. Include every index exactly once."}}},
}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:80]


def norm_venue(v: str | None) -> str:
    v = (v or "").lower()
    v = re.sub(r"\b(the|of|durham|nc)\b", " ", v)
    return re.sub(r"[^a-z0-9]+", "", v)


def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d.replace(tzinfo=TZ) if d.tzinfo is None else d.astimezone(TZ)


async def claude_tool(client: AsyncAnthropic, sem, model: str, prompt: str, tool: dict) -> dict | None:
    req = {"model": model, "prompt": prompt, "tool": tool["name"]}
    hit = cache.get("claude", req)
    if hit is not None:
        return hit
    async with sem:
        msg = await client.messages.create(
            model=model, max_tokens=16000, tools=[tool],
            tool_choice={"type": "tool", "name": tool["name"]},
            messages=[{"role": "user", "content": prompt}])
    out = next((b.input for b in msg.content if b.type == "tool_use"), None)
    if msg.stop_reason == "max_tokens":
        log.warning("output truncated (max_tokens); result may be partial")
    if out is not None:
        cache.put("claude", req, out)
    return out


def to_event(raw: dict, page: dict, now: datetime) -> dict | None:
    start = parse_dt(raw.get("start"))
    if not start or not raw.get("title"):
        return None
    end = parse_dt(raw.get("end"))
    srcs = [u for u in [raw.get("event_url"), page["url"]] if u]
    free = raw.get("free")
    return {
        "id": f"{slug(raw['title'])}-{start.date().isoformat()}",
        "title": raw["title"].strip(),
        "start": start.isoformat(),
        "end": end.isoformat() if end and end >= start else None,
        "venue": {"name": raw.get("venue_name") or "Unknown venue", "address": raw.get("venue_address")},
        "description": raw.get("description"),
        "category": raw.get("category") if raw.get("category") in CATS else None,
        "tags": None,
        "cost": {"free": free, "min": raw.get("price_min"), "max": raw.get("price_max")},
        "commitment": None,
        "tickets": {"status": "unknown", "url": raw.get("ticket_url"), "onsale_date": None,
                    "checked_at": now.isoformat(timespec="seconds")} if raw.get("ticket_url") else None,
        "recurrence": raw.get("recurrence"),
        "edition": None,
        "sources": list(dict.fromkeys(srcs)),
    }


def merge(group: list[dict]) -> dict:
    """Keep clearest (shortest non-empty) title, longest description, union sources, earliest start."""
    base = dict(min(group, key=lambda e: e["start"]))
    base["title"] = min((e["title"] for e in group), key=len)
    base["description"] = max((e["description"] or "" for e in group), key=len) or None
    base["sources"] = list(dict.fromkeys(u for e in group for u in e["sources"]))
    for k in ("end", "category", "recurrence", "tickets"):
        base[k] = base[k] or next((e[k] for e in group if e[k]), None)
    if base["venue"].get("address") is None:
        base["venue"]["address"] = next((e["venue"]["address"] for e in group if e["venue"].get("address")), None)
    if base["cost"].get("free") is None:
        base["cost"] = next((e["cost"] for e in group if e["cost"].get("free") is not None), base["cost"])
    base["id"] = f"{slug(base['title'])}-{base['start'][:10]}"
    return base


async def dedup(client, sem, events: list[dict]) -> list[dict]:
    # 1) exact id collisions (same title + date) merge without asking
    by_id = defaultdict(list)
    for e in events:
        by_id[e["id"]].append(e)
    events = [merge(g) for g in by_id.values()]
    # 2) group by date + venue; ask Claude within groups
    groups = defaultdict(list)
    for e in events:
        groups[(e["start"][:10], norm_venue(e["venue"]["name"]))].append(e)
    out, tasks = [], []
    for g in groups.values():
        if len(g) == 1:
            out.append(g[0])
        else:
            tasks.append(g)

    async def resolve(g):
        listing = "\n".join(f"{i}. {e['title']} | {e['start']} | {e['venue']['name']} | {(e['description'] or '')[:200]}"
                            for i, e in enumerate(g))
        res = await claude_tool(client, sem, config.EXTRACT_MODEL,
                                f"These entries share a date and venue. Which are the same event?\n{listing}", DEDUP_TOOL)
        seen, merged = set(), []
        for idxs in (res or {}).get("groups", []):
            idxs = [i for i in idxs if isinstance(i, int) and 0 <= i < len(g) and i not in seen]
            seen.update(idxs)
            if idxs:
                merged.append(merge([g[i] for i in idxs]))
        merged += [g[i] for i in range(len(g)) if i not in seen]
        return merged

    for res in await asyncio.gather(*(resolve(g) for g in tasks), return_exceptions=True):
        if isinstance(res, Exception):
            log.error("dedup group failed: %s", res)
        else:
            out.extend(res)
    # ids must be unique: suffix any leftover collision (different events, same title/date)
    seen = defaultdict(int)
    for e in sorted(out, key=lambda e: e["start"]):
        seen[e["id"]] += 1
        if seen[e["id"]] > 1:
            e["id"] = f"{e['id']}-{seen[e['id']]}"
    return sorted(out, key=lambda e: e["start"])


async def main() -> list[dict]:
    load_dotenv()
    client = AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    sem = asyncio.Semaphore(CONCURRENCY)
    now = datetime.now(TZ)
    today = now.date()
    horizon = today + timedelta(days=config.PLAN_AHEAD_DAYS)
    pages = json.loads(RAW.read_text())

    async def one(page):
        prompt = PROMPT.format(today=today.isoformat(), weekday=today.strftime("%A"),
                               url=page["url"], markdown=page["markdown"][:MAX_CHARS])
        res = await claude_tool(client, sem, config.EXTRACT_MODEL, prompt, TOOL)
        return [e for r in (res or {}).get("events", []) if (e := to_event(r, page, now))]

    results = await asyncio.gather(*(one(p) for p in pages), return_exceptions=True)
    events = []
    for page, res in zip(pages, results):
        if isinstance(res, Exception):
            log.error("%s: extraction failed (%s)", page["url"], res)
            continue
        log.info("%s: %d events", page["url"], len(res))
        events.extend(res)

    def in_window(e):
        end = parse_dt(e["end"]) or parse_dt(e["start"])
        return end.date() >= today and parse_dt(e["start"]).date() <= horizon
    kept = [e for e in events if in_window(e)]
    log.info("extracted %d, in window %d", len(events), len(kept))
    final = await dedup(client, sem, kept)
    OUT.write_text(json.dumps(final, indent=2))
    log.info("normalize: %d events -> %s", len(final), OUT)
    return final


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
