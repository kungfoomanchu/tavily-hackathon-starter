"""Stage 2: data/raw_pages.json -> data/events.json (Claude extraction + dedup).
Run: uv run python -m gather.normalize"""
import asyncio, json, logging, os, pathlib, re
from collections import defaultdict
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

import jsonschema
from anthropic import AsyncAnthropic
from dotenv import load_dotenv

import config
from gather import cache, totc
from gather.area import event_in_triangle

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
    "outside_triangle": {"type": ["boolean", "null"], "description": "true if the page or the venue address places the event outside the Triangle, NC (Raleigh, Durham, Chapel Hill and nearby towns in Wake, Durham, Orange, Chatham and Johnston counties). null if unclear."},
}
TOOL = {
    "name": "record_events",
    "schema": {"type": "object", "additionalProperties": False, "required": ["events"], "properties": {"events": {
        "type": "array", "items": {"type": "object", "additionalProperties": False,
                                   "required": list(EVENT_PROPS), "properties": EVENT_PROPS}}}},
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
    "schema": {"type": "object", "additionalProperties": False, "required": ["groups"], "properties": {"groups": {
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
    """One structured-output call (output_config.format json_schema); cached by request."""
    req = {"model": model, "prompt": prompt, "schema": tool["schema"]}
    hit = cache.get("claude", req)
    if hit is not None:
        return hit
    async with sem:
        msg = await client.messages.create(
            model=model, max_tokens=16000,
            output_config={"format": {"type": "json_schema", "schema": tool["schema"]}},
            messages=[{"role": "user", "content": prompt}])
    if msg.stop_reason in ("max_tokens", "refusal"):
        log.warning("%s: stop_reason=%s; skipping result", tool["name"], msg.stop_reason)
        return None
    text = next((b.text for b in msg.content if b.type == "text"), None)
    out = json.loads(text) if text else None
    if out is not None:
        cache.put("claude", req, out)
    return out


def to_event(raw: dict, page: dict, now: datetime) -> dict | None:
    start = parse_dt(raw.get("start"))
    if not start or not raw.get("title") or raw.get("outside_triangle") is True:
        return None
    end = parse_dt(raw.get("end"))
    if event_in_triangle({"venue": {"name": raw.get("venue_name"), "address": raw.get("venue_address")}}) is False:
        return None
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
    base["venue"], base["cost"] = dict(base["venue"]), dict(base["cost"])
    base["title"] = min((e["title"] for e in group), key=len)
    base["description"] = max((e["description"] or "" for e in group), key=len) or None
    base["sources"] = list(dict.fromkeys(u for e in group for u in e["sources"]))
    for k in ("end", "category", "recurrence", "tickets"):
        base[k] = base[k] or next((e[k] for e in group if e[k]), None)
    if base["venue"]["name"] == "Unknown venue":
        base["venue"] = dict(next((e["venue"] for e in group if e["venue"]["name"] != "Unknown venue"), base["venue"]))
    if base["venue"].get("address") is None:
        base["venue"]["address"] = next((e["venue"]["address"] for e in group if e["venue"].get("address")), None)
    if base["cost"].get("free") is None:
        base["cost"] = next((e["cost"] for e in group if e["cost"].get("free") is not None), base["cost"])
    base["id"] = f"{slug(base['title'])}-{base['start'][:10]}"
    return base


def title_words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 3 and w not in ("durham", "raleigh", "triangle", "with", "from")}


def candidate_groups(events: list[dict]) -> list[list[dict]]:
    """Union-find within each date: link same normalized venue or >=50% title-word overlap."""
    by_day = defaultdict(list)
    for e in events:
        by_day[e["start"][:10]].append(e)
    groups = []
    for day in by_day.values():
        parent = list(range(len(day)))
        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i, a in enumerate(day):
            for j in range(i + 1, len(day)):
                b = day[j]
                va, vb = norm_venue(a["venue"]["name"]), norm_venue(b["venue"]["name"])
                wa, wb = title_words(a["title"]), title_words(b["title"])
                same_venue = va and va == vb and va != "unknownvenue"
                similar = wa and wb and len(wa & wb) / min(len(wa), len(wb)) >= 0.5
                if same_venue or similar:
                    parent[find(i)] = find(j)
        comp = defaultdict(list)
        for i, e in enumerate(day):
            comp[find(i)].append(e)
        groups.extend(comp.values())
    return groups


def merge_obvious(events: list[dict]) -> list[dict]:
    """Merge listings that share a start time and a named venue and have nearly the same title words."""
    out = []
    for e in events:
        venue, words = norm_venue(e["venue"]["name"]), title_words(e["title"])
        for i, o in enumerate(out):
            other = title_words(o["title"])
            if (venue and venue != "unknownvenue" and venue == norm_venue(o["venue"]["name"]) and e["start"] == o["start"]
                    and words and other and len(words & other) / max(len(words), len(other)) >= 0.75):
                out[i] = merge([o, e])
                break
        else:
            out.append(e)
    return out


async def dedup(client, sem, events: list[dict]) -> list[dict]:
    # 1) same title, date and venue merge without asking ("Open Mic Night" runs at several bars on one night)
    by_id = defaultdict(list)
    for e in events:
        by_id[e["id"], norm_venue(e["venue"]["name"])].append(e)
    events = merge_obvious([merge(g) for g in by_id.values()])
    # 2) candidate groups within one date: same venue, or similar titles (catches "Unknown venue"
    #    and venue-name variants). Ask Claude within each candidate group. Never across dates.
    out, tasks = [], []
    for g in candidate_groups(events):
        if len(g) == 1:
            out.append(g[0])
        else:
            tasks.append(g)

    async def resolve(g):
        listing = "\n".join(f"{i}. {e['title']} | {e['start']} | {e['venue']['name']} | {(e['description'] or '')[:200]}"
                            for i, e in enumerate(g))
        res = await claude_tool(client, sem, config.EXTRACT_MODEL,
                                f"These entries share a date and either a venue or a similar title. Which describe the same real-world event? Different shows at one venue are different events.\n{listing}", DEDUP_TOOL)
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
        if "/events/view-date/" in page["url"]:  # fixed layout: no Claude call
            return [e for r in totc.nearby(totc.parse(page["markdown"])) if (e := to_event(r, page, now))]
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
    schema = json.loads(pathlib.Path("schema/event.schema.json").read_text())
    valid = []
    for e in final:
        try:
            jsonschema.validate(e, schema)
            valid.append(e)
        except jsonschema.ValidationError as err:
            log.warning("%s: dropped, schema error: %s", e.get("id"), err.message)
    final = valid
    OUT.write_text(json.dumps(final, indent=2))
    log.info("normalize: %d events -> %s", len(final), OUT)
    return final


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
