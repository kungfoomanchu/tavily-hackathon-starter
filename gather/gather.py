"""Stage 1: fetch source pages with Tavily -> data/raw_pages.json.
Methods: crawl, extract, feed (extract an RSS feed, then extract each listed post).
Run: uv run python -m gather.gather [--only "Carolina Theatre"]"""
import argparse, asyncio, json, logging, os, pathlib, re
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
FEED_ITEM = re.compile(r"### \[([^\]]+)\]\((https?://[^)\s]+)\)")


async def tavily(client: AsyncTavilyClient, req: dict) -> tuple[dict, int]:
    """Cached Tavily call. req["op"] is crawl or extract; the rest are SDK kwargs."""
    resp = cache.get("tavily", req)
    if resp is not None:
        return resp, 0
    kwargs = {k: v for k, v in req.items() if k != "op" and v is not None}
    call = client.crawl if req["op"] == "crawl" else client.extract
    resp = await call(**kwargs, include_usage=True)
    if resp.get("results") or not resp.get("failed_results"):  # never cache a total failure
        cache.put("tavily", req, resp)
    return resp, (resp.get("usage") or {}).get("credits", 0)


def extract_req(urls: list[str]) -> dict:
    return {"op": "extract", "urls": urls, "format": "markdown", "extract_depth": "advanced"}


async def feed_posts(client: AsyncTavilyClient, src: dict) -> tuple[list[dict], int]:
    """RSS feed -> post URLs (minus titles matching src["skip_titles"]) -> extract posts, 20 per call."""
    resp, credits = await tavily(client, extract_req([src["url"]]))
    md = "".join(r.get("raw_content") or "" for r in resp.get("results") or [])
    skip = re.compile(src["skip_titles"], re.I) if src.get("skip_titles") else None
    urls = list(dict.fromkeys(u for t, u in FEED_ITEM.findall(md) if not (skip and skip.search(t))))
    log.info("%s: feed lists %d posts to extract", src["name"], len(urls))
    results = []
    for i in range(0, len(urls), 20):
        r, c = await tavily(client, extract_req(urls[i:i + 20]))
        credits += c
        results.append(r)
    # the site intermittently rejects URLs; retry failures one at a time, up to 3 rounds
    failed = [f["url"] for r in results for f in r.get("failed_results") or []]
    for r in results:
        r["failed_results"] = []
    for _ in range(3):
        if not failed:
            break
        still = []
        for u in failed:
            await asyncio.sleep(1)
            try:
                r, c = await tavily(client, extract_req([u]))
            except Exception as e:
                log.warning("%s: retry error %s (%s)", src["name"], u, e)
                still.append(u)
                continue
            credits += c
            if r.get("results"):
                results.append(r)
            else:
                still.append(u)
        failed = still
    results.append({"results": [], "failed_results": [{"url": u} for u in failed]})
    return results, credits


async def fetch(client: AsyncTavilyClient, src: dict) -> tuple[list[dict], int]:
    """Return (pages, credits_used) for one source. Every Tavily call is cached by request."""
    if src["method"] == "crawl":
        resp, credits = await tavily(client, {
            "op": "crawl", "url": src["url"], "instructions": CRAWL_INSTRUCTIONS, "max_depth": 2,
            "limit": 25, "format": "markdown", "select_paths": src.get("select_paths")})
        resps = [resp]
    elif src["method"] == "feed":
        resps, credits = await feed_posts(client, src)
    else:
        resp, credits = await tavily(client, extract_req([src["url"]]))
        resps = [resp]
    now = datetime.now(ZoneInfo(config.TIMEZONE)).isoformat(timespec="seconds")
    pages = []
    for resp in resps:
        for f in resp.get("failed_results") or []:
            log.warning("%s: failed %s", src["name"], f.get("url"))
        pages += [{"source": src["name"], "url": r["url"], "markdown": r.get("raw_content") or "", "fetched_at": now}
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
    if only and OUT.exists():  # keep other sources' pages; replace only this source's
        pages = [p for p in json.loads(OUT.read_text()) if p["source"] != only] + pages
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(pages, indent=1))
    log.info("gather: %d pages -> %s; Tavily credits this run: %s", len(pages), OUT, total)
    return pages


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="run a single source by name")
    asyncio.run(main(ap.parse_args().only))
