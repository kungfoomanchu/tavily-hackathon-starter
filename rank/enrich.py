"""Stage 4: data/shortlist.json -> data/enriched.json.
Classify every shortlisted event (Claude), check ticket pages (Tavily extract + Claude),
and gather popularity evidence for weekend events (Tavily search).
Run: uv run python -m rank.enrich"""
import asyncio, logging, os, re
from datetime import date, datetime, timedelta

from anthropic import AsyncAnthropic
from dotenv import load_dotenv
from tavily import AsyncTavilyClient

import config
from gather.sources import SOURCES
from rank.common import (DATA, TZ, claude_json, domain, load, log_credits, save, setup_logging,
                         tavily, words)
from rank.shortlist import BIG_VENUE, TICKETED_SITES

log = logging.getLogger("rank.enrich")
STAGE = "enrich"
COVERAGE_LOOKBACK_DAYS = 60   # spec says start_date=<today>, which only finds pages published from today on
SNIPPET_CHARS = 3000
TICKET_CHARS = 20_000
# Ticket sellers, social media and aggregators don't show independent coverage.
NOT_COVERAGE = ("ticketmaster.", "seatgeek.", "vividseats.", "axs.", "stubhub.", "eventbrite.", "setlist.fm",
                "facebook.", "instagram.", "x.com", "twitter.", "tiktok.", "youtube.", "tavily.com", "dating")
CATS = ["market", "festival", "music", "theater", "film", "food", "sports", "talk", "family", "outdoors", "other"]

CLASSIFY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["commitment", "ticket_url", "recurrence", "edition", "category", "tags", "touring", "act"],
    "properties": {
        "commitment": {"enum": ["show_up", "reserve", "plan_ahead", None]},
        "ticket_url": {"type": ["string", "null"]},
        "recurrence": {"enum": ["one_off", "annual", "seasonal", "monthly", "weekly", None]},
        "edition": {"type": ["integer", "null"]},
        "category": {"enum": CATS + [None]},
        "tags": {"type": "array", "items": {"type": "string"}},
        "touring": {"type": "boolean", "description": "A touring act or a franchise format that also runs in other cities."},
        "act": {"type": ["string", "null"], "description": "Performer or franchise name to search for in other cities, else null."},
    },
}
CLASSIFY_PROMPT = """Today is {today}. Timezone America/New_York.
Classify this event in the Triangle, NC (Raleigh, Durham, Chapel Hill and nearby) for a weekend guide.

commitment:
- show_up: walk in, no ticket or RSVP needed
- reserve: free RSVP, or a cheap ticket unlikely to sell out
- plan_ahead: ticketed and may sell out. Default to plan_ahead for arenas and performing arts centers unless the text says otherwise.
recurrence: one_off, annual, seasonal, monthly, weekly. edition: the ordinal if stated ("8th annual" -> 8), else null.
category: one of {cats}. tags: up to five short lowercase tags such as outdoor, indoor, free, all-ages, ticketed, family, 21+.
ticket_url: a ticket purchase link if the event data or page text gives one, else null.

Use only what the event data and page text say. If they do not support a field, use null. Never guess.

<event>
{event}
</event>
<page_text>
{page}
</page_text>"""

TICKET_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["status", "onsale_date", "quote", "purchase_url"],
    "properties": {
        "purchase_url": {"type": ["string", "null"], "description": "The page's own Buy Tickets link for this date, copied exactly, else null"},
        "status": {"enum": ["available", "limited", "sold_out", "unknown"]},
        "onsale_date": {"type": ["string", "null"], "description": "YYYY-MM-DD if tickets are not on sale yet and the page gives the date"},
        "quote": {"type": ["string", "null"], "description": "The exact short phrase from the page that shows the status"},
    },
}
TICKET_PROMPT = """Today is {today}. This is the ticket page for "{title}" on {start}.
What is the ticket status for that date?
- available: on sale (for example a working "Buy Tickets" link), no scarcity signal
- limited: "few tickets left", "selling fast", "limited availability", or similar
- sold_out: "sold out", "waitlist only", or similar
- unknown: the page does not say
Quote the phrase you used. Never guess.

<page>
{page}
</page>"""


def page_snippet(e: dict, pages_by_url: dict[str, str]) -> str:
    """The part of a gathered source page around the event's title (free: no API call)."""
    title_re = re.compile(re.escape(e["title"][:40]), re.I)
    for url in e["sources"]:
        md = pages_by_url.get(url)
        if not md:
            continue
        m = title_re.search(md)
        mid = m.start() if m else 0
        return md[max(0, mid - SNIPPET_CHARS // 3): mid + SNIPPET_CHARS]
    return "(no page text available)"


async def classify(e, pages_by_url, claude, sem, today):
    event = {k: e.get(k) for k in ("title", "start", "end", "venue", "description", "cost", "tickets", "recurrence", "category", "sources")}
    res = await claude_json(claude, sem, config.EXTRACT_MODEL, "low",
                            CLASSIFY_PROMPT.format(today=today, cats=", ".join(CATS), event=event,
                                                   page=page_snippet(e, pages_by_url)), CLASSIFY_SCHEMA)
    if not res:
        return
    for k in ("commitment", "recurrence", "edition", "category"):
        if res.get(k) is not None:
            e[k] = res[k]
    e["tags"] = res.get("tags") or e.get("tags")
    if e.get("commitment") is None and BIG_VENUE.search(e["venue"]["name"] or ""):
        e["commitment"] = "plan_ahead"
    tickets = dict(e.get("tickets") or {"status": "unknown", "url": None, "onsale_date": None, "checked_at": None})
    tickets["url"] = tickets.get("url") or res.get("ticket_url")
    if not tickets["url"] and e.get("commitment") == "plan_ahead":  # venue's own event page shows ticket status
        tickets["url"] = next((u for u in e["sources"] if any(site in u for site in TICKETED_SITES)), None)
    if e.get("commitment") == "show_up":
        tickets["status"] = "not_needed"
    e["tickets"] = tickets
    e["_touring"], e["_act"] = res.get("touring", False), res.get("act")


async def check_tickets(events, tv, claude, sem, tsem, now):
    """Batch-extract ticket pages (20 URLs per call), then read the status with Claude."""
    todo = [e for e in events if e.get("commitment") in ("plan_ahead", "reserve") and e["tickets"].get("url")]
    urls = list(dict.fromkeys(e["tickets"]["url"] for e in todo))
    texts: dict[str, str] = {}
    for i in range(0, len(urls), 20):
        resp = await tavily(tv, tsem, STAGE, "extract", urls=urls[i:i + 20], format="markdown",
                            extract_depth="advanced")  # basic misses JS-loaded ticket widgets
        for r in (resp or {}).get("results", []):
            texts[r["url"]] = r.get("raw_content") or ""
    checked = now.isoformat(timespec="seconds")

    async def one(e):
        text = texts.get(e["tickets"]["url"])
        e["tickets"]["checked_at"] = checked
        if not text:
            e["tickets"]["status"] = e["tickets"].get("status") or "unknown"
            return
        res = await claude_json(claude, sem, config.EXTRACT_MODEL, "low",
                                TICKET_PROMPT.format(today=now.date(), title=e["title"], start=e["start"],
                                                     page=text[:TICKET_CHARS]), TICKET_SCHEMA)
        if res:
            e["tickets"]["status"] = res["status"]
            e["tickets"]["onsale_date"] = res.get("onsale_date")
            if res.get("purchase_url") and res["purchase_url"] in text:  # only links really on the page
                e["tickets"]["url"] = res["purchase_url"]
            if res.get("quote") and res["status"] != "unknown":
                e["_ticket_evidence"] = {"claim": res["quote"], "url": e["tickets"]["url"]}
    await asyncio.gather(*(one(e) for e in todo))
    log.info("ticket pages: %d events, %d pages read", len(todo), len(texts))


def trim(resp) -> list[dict]:
    return [{"title": r.get("title"), "url": r["url"], "content": (r.get("content") or "")[:800]}
            for r in (resp or {}).get("results", [])]


async def research(e, tv, tsem, today: date):
    """Three popularity searches for one weekend event; results kept with their URLs."""
    local = sorted({domain(s["url"]) for s in SOURCES} | {domain(u) for u in e["sources"]})
    title = e["title"]
    where = e.get("town") or "Raleigh Durham"
    calls = [
        tavily(tv, tsem, STAGE, "search", query=f"{title} {where} {today.year - 1}",
               search_depth="advanced", max_results=5),
        tavily(tv, tsem, STAGE, "search", query=f"{title} {where}",
               start_date=(today - timedelta(days=COVERAGE_LOOKBACK_DAYS)).isoformat(), max_results=10),
    ]
    if e.get("_touring"):
        calls.append(tavily(tv, tsem, STAGE, "search", query=f"{e.get('_act') or title} attendance OR review",
                            exclude_domains=local, max_results=5))
    track, coverage, *other = await asyncio.gather(*calls)
    key = words(title)
    cov = [r for r in trim(coverage)
           if key and len(key & words(f"{r['title']} {r['content']}")) / len(key) >= 0.5
           and not any(bad in domain(r["url"]) for bad in NOT_COVERAGE)]
    e["_research"] = {
        "track_record": trim(track),
        "coverage": cov,
        "coverage_domains": sorted({domain(r["url"]) for r in cov}),
        "other_cities": trim(other[0]) if other else [],
    }


async def run(shortlist: dict) -> dict:
    load_dotenv()
    claude = AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    tv = AsyncTavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    sem, tsem = asyncio.Semaphore(8), asyncio.Semaphore(8)
    now = datetime.now(TZ)
    raw = DATA / "raw_pages.json"
    pages_by_url = {p["url"]: p["markdown"] for p in load(raw)} if raw.exists() else {}
    events = shortlist["events"]

    await asyncio.gather(*(classify(e, pages_by_url, claude, sem, now.date().isoformat()) for e in events))
    await check_tickets(events, tv, claude, sem, tsem, now)
    weekend_ids = set(shortlist["weekend_ids"])
    await asyncio.gather(*(research(e, tv, tsem, now.date()) for e in events if e["id"] in weekend_ids))
    log_credits(STAGE)
    return shortlist


def main() -> dict:
    out = asyncio.run(run(load(DATA / "shortlist.json")))
    save(DATA / "enriched.json", out)
    return out


if __name__ == "__main__":
    setup_logging()
    main()
