"""Stage 1: fetch source pages with Tavily -> data/raw_pages.json.
Run: uv run python -m gather.gather [--only "Carolina Theatre"]"""
import argparse, asyncio, json, logging, os, pathlib
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from tavily import AsyncTavilyClient

import config
from gather import cache
from gather.sources import SOURCES

log = logging.getLogger("gather")
OUT = pathlib.Path("data/raw_pages.json")
CRAWL_INSTRUCTIONS = "Find pages listing upcoming events with dates"


async def fetch(client: AsyncTavilyClient, src: dict) -> tuple[list[dict], int]:
    """Return (pages, credits_used) for one source. Cached by request."""
    if src["method"] == "crawl":
        req = {"op": "crawl", "url": src["url"], "instructions": CRAWL_INSTRUCTIONS, "max_depth": 2,
               "limit": 25, "format": "markdown", "select_paths": src.get("select_paths")}
    else:
        req = {"op": "extract", "urls": [src["url"]], "format": "markdown", "extract_depth": "advanced"}
    resp = cache.get("tavily", req)
    fresh = resp is None
    if fresh:
        kwargs = {k: v for k, v in req.items() if k not in ("op",) and v is not None}
        call = client.crawl if src["method"] == "crawl" else client.extract
        resp = await call(**kwargs, include_usage=True)
        cache.put("tavily", req, resp)
    credits = (resp.get("usage") or {}).get("credits", 0) if fresh else 0
    for f in resp.get("failed_results") or []:
        log.warning("%s: failed %s", src["name"], f.get("url"))
    now = datetime.now(ZoneInfo(config.TIMEZONE)).isoformat(timespec="seconds")
    pages = [{"source": src["name"], "url": r["url"], "markdown": r.get("raw_content") or "", "fetched_at": now}
             for r in resp.get("results") or []]
    return [p for p in pages if p["markdown"].strip()], credits


async def main(only: str | None = None) -> list[dict]:
    load_dotenv()
    client = AsyncTavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    sources = [s for s in SOURCES if not only or s["name"] == only]
    results = await asyncio.gather(*(fetch(client, s) for s in sources), return_exceptions=True)
    pages, total = [], 0
    for src, res in zip(sources, results):
        if isinstance(res, Exception):
            log.error("%s: skipped (%s)", src["name"], res)
            continue
        got, credits = res
        total += credits
        if not got:
            log.warning("%s: empty content, skipped", src["name"])
        log.info("%s: %d pages, %s credits", src["name"], len(got), credits)
        pages.extend(got)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(pages, indent=1))
    log.info("gather: %d pages -> %s; Tavily credits this run: %s", len(pages), OUT, total)
    return pages


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="run a single source by name")
    asyncio.run(main(ap.parse_args().only))
