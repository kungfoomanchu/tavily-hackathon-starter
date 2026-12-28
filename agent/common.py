"""Shared helpers for Lane 4: loading the ranked lists and building absolute URLs."""
import json
import logging
import pathlib
from datetime import datetime, timedelta
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import config

log = logging.getLogger("agent")

ROOT = pathlib.Path(__file__).resolve().parent.parent
TZ = ZoneInfo(config.TIMEZONE)

# data file name -> served URL path (spec: plan_ahead.json is served as /plan-ahead.json)
LISTS = {"weekend": ("weekend.json", "/weekend.json"), "more": ("more.json", "/more.json"),
         "plan_ahead": ("plan_ahead.json", "/plan-ahead.json")}


def site_url(path: str = "") -> str:
    return config.SITE_URL.rstrip("/") + path


def site_domain() -> str:
    return urlparse(config.SITE_URL).netloc


def event_url(event_id: str) -> str:
    return site_url(f"/event/{event_id}/")


def event_ics_url(event_id: str) -> str:
    return site_url(f"/event/{event_id}.ics")


def parse_dt(s: str | None) -> datetime | None:
    """ISO 8601 with offset -> aware datetime in the site timezone."""
    if not s:
        return None
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:  # schema says offsets are required; assume local if missing
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def is_date_only(dt: datetime | None) -> bool:
    """A 00:00:00 start almost always means the source gave a date but no time."""
    return dt is not None and (dt.hour, dt.minute, dt.second) == (0, 0, 0)


def is_multi_day(start: datetime, end: datetime | None) -> bool:
    """A run of several days (exhibit, light show, theater run) rather than one sitting."""
    return end is not None and end - start > timedelta(hours=24)


def resolve_data_dir(data_dir: str | None) -> pathlib.Path:
    """Use data/ when it has weekend.json, otherwise fall back to fixtures/."""
    if data_dir:
        return (ROOT / data_dir).resolve()
    if (ROOT / "data" / "weekend.json").exists():
        return ROOT / "data"
    log.warning("data/weekend.json not found; using fixtures/")
    return ROOT / "fixtures"


def load_list(data_dir: pathlib.Path, name: str) -> dict:
    """Load weekend or plan_ahead wrapper. A missing file yields an empty list, not a crash."""
    path = data_dir / LISTS[name][0]
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        log.warning("%s missing; treating as empty", path)
    except json.JSONDecodeError as err:
        log.error("%s is not valid JSON (%s); treating as empty", path, err)
    return {"generated_at": None, "weekend_start": None, "weekend_end": None, "events": []}
