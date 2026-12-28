"""The rest of the weekend: data/events.json minus the picks -> data/more.json. No API calls.
Run: uv run python -m rank.more"""
import logging
from datetime import datetime

from gather.area import event_in_triangle, event_town
from rank.common import DATA, TZ, collapse_repeats, in_window, load, repeat_key, save, setup_logging, target_weekend

log = logging.getLogger("rank.more")


def build(events: list[dict], weekend: dict) -> dict:
    """Same wrapper as weekend.json. Unscored, in date order, one entry per event."""
    ws, we = target_weekend(weekend["weekend_start"], datetime.now(TZ).date())
    picked = {repeat_key(e) for e in weekend["events"]}
    rest = [e for e in events if in_window(e, ws, we) and event_in_triangle(e) is not False and repeat_key(e) not in picked]
    rest = [{**e, "town": event_town(e)} for e in collapse_repeats(rest)]
    log.info("%s: %d more events beyond %d picks", weekend["weekend_start"], len(rest), len(picked))
    return {k: weekend[k] for k in ("generated_at", "weekend_start", "weekend_end")} | {"events": rest}


def main() -> dict:
    out = build(load(DATA / "events.json"), load(DATA / "weekend.json"))
    save(DATA / "more.json", out)
    return out


if __name__ == "__main__":
    setup_logging()
    main()
