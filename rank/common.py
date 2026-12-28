"""Shared helpers for Lane 2: target weekend, cached Claude/Tavily calls, credit logging, IO."""
import argparse, asyncio, json, logging, pathlib, re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import config
from gather import cache

log = logging.getLogger("rank")
TZ = ZoneInfo(config.TIMEZONE)
DATA = pathlib.Path("data")
CREDITS: dict[str, float] = defaultdict(float)   # Tavily credits spent this run, per stage
CALLS: dict[str, int] = defaultdict(int)         # live (uncached) Tavily calls, per stage
FALLBACK_BETA = "server-side-fallback-2026-07-01"


# ---------- dates ----------

def parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d.replace(tzinfo=TZ) if d.tzinfo is None else d.astimezone(TZ)


def target_weekend(override: str | None, today: date) -> tuple[datetime, datetime]:
    """Friday 17:00 to Sunday 23:59:59 local. Sat/Sun: current weekend; otherwise the coming one."""
    if override:
        fri = date.fromisoformat(override)
        if fri.weekday() != 4:
            raise SystemExit(f"--weekend-start {override} is not a Friday")
    else:
        wd = today.weekday()  # Mon=0 .. Sun=6
        fri = today - timedelta(days=wd - 4) if wd >= 5 else today + timedelta(days=4 - wd)
    start = datetime.combine(fri, time(17, 0), TZ)
    end = datetime.combine(fri + timedelta(days=2), time(23, 59, 59), TZ)
    return start, end


def event_end(e: dict) -> datetime:
    return parse_dt(e.get("end")) or parse_dt(e["start"]) + timedelta(hours=2)


def in_window(e: dict, start: datetime, end: datetime) -> bool:
    return parse_dt(e["start"]) <= end and event_end(e) >= start


def repeat_key(e: dict) -> tuple[str, str]:
    """The same title at the same venue is one event, whatever the date."""
    return " ".join(e["title"].lower().split()), " ".join((e["venue"]["name"] or "").lower().split())


def collapse_repeats(events: list[dict]) -> list[dict]:
    """One entry per event, on its earliest date; "dates" lists every start when there are several."""
    groups: dict[tuple, list[dict]] = {}
    for e in sorted(events, key=lambda e: parse_dt(e["start"])):
        groups.setdefault(repeat_key(e), []).append(e)
    out = []
    for first, *rest in groups.values():
        # a run listed once with its end date, and again day by day, already covers those days
        later = [e["start"] for e in rest if parse_dt(e["start"]).date() > event_end(first).date()]
        out.append({**first, "dates": [first["start"], *later]} if later else first)
    return out


# ---------- CLI + IO ----------

def args(desc: str) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=desc)
    p.add_argument("--weekend-start", help="YYYY-MM-DD, a Friday (demos and back-tests)")
    p.add_argument("--use-fixtures", action="store_true", help="read fixtures/events.json instead of data/events.json")
    return p.parse_args()


def load(path: pathlib.Path):
    return json.loads(path.read_text())


def save(path: pathlib.Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    log.info("wrote %s", path)


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower())
            if len(w) > 3 and w not in ("durham", "raleigh", "triangle", "with", "from", "the", "and", "tour", "live")}


# ---------- Tavily (cached, credits logged) ----------

async def tavily(client, sem: asyncio.Semaphore, stage: str, method: str, **params) -> dict | None:
    req = {"method": method, **params}
    hit = cache.get("tavily", req)
    if hit is not None:
        return hit
    try:
        async with sem:
            resp = await getattr(client, method)(include_usage=True, **params)
    except Exception as err:  # failed call: log and skip, never crash the run
        log.warning("tavily %s failed (%s): %s", method, params.get("query") or params.get("urls"), err)
        return None
    CALLS[stage] += 1
    CREDITS[stage] += float((resp.get("usage") or {}).get("credits") or 0)
    cache.put("tavily", req, resp)
    return resp


def log_credits(stage: str) -> None:
    log.info("%s: %d live Tavily calls, %.1f credits", stage, CALLS[stage], CREDITS[stage])


# ---------- Claude (structured output, cached) ----------

async def claude_json(client, sem: asyncio.Semaphore, model: str, effort: str, prompt: str,
                      schema: dict, system: str | None = None) -> dict | None:
    req = {"model": model, "effort": effort, "system": system, "prompt": prompt, "schema": schema}
    hit = cache.get("claude", req)
    if hit is not None:
        return hit
    kwargs = {"system": system} if system else {}
    try:
        async with sem:
            msg = await client.beta.messages.create(
                model=model, max_tokens=16000,
                betas=[FALLBACK_BETA], fallbacks="default",   # re-run elsewhere on a policy decline
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                messages=[{"role": "user", "content": prompt}], **kwargs)
    except Exception as err:
        log.warning("claude call failed: %s", err)
        return None
    if msg.stop_reason in ("max_tokens", "refusal"):
        log.warning("claude stop_reason=%s; skipping", msg.stop_reason)
        return None
    text = next((b.text for b in msg.content if b.type == "text"), None)
    try:
        out = json.loads(text) if text else None
    except json.JSONDecodeError:
        log.warning("claude returned invalid JSON; skipping")
        return None
    if out is not None:
        cache.put("claude", req, out)
    return out


def public(e: dict) -> dict:
    """Drop Lane 2's internal keys (prefixed with _) before writing contract files."""
    return {k: v for k, v in e.items() if not k.startswith("_")}
