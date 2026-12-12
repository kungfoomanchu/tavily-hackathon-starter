"""Stage 5: data/enriched.json -> data/weekend.json, data/plan_ahead.json.
Claude scores each weekend event against the rubric with evidence; code checks the evidence and sums.
Run: uv run python -m rank.rank"""
import asyncio, json, logging, os, pathlib
from datetime import datetime

import jsonschema
from anthropic import AsyncAnthropic
from dotenv import load_dotenv

import config
from rank.common import DATA, TZ, claude_json, load, public, save, setup_logging

log = logging.getLogger("rank.rank")
RUBRIC = {  # signal: (max points, full marks when)
    "rarity": (25, "One-off or annual. Weekly events score near zero."),
    "coverage": (25, "Listed or written about by four or more independent sites."),
    "track_record": (20, "Prior editions with reported crowds, or several years running."),
    "scale": (15, "The page signals size: street closures, many vendors, multiple stages, large venue."),
    "other_cities": (10, "The act or format drew well elsewhere."),
    "venue": (5, "The venue is a known draw in Durham."),
}
EVIDENCE = {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["claim", "url"],
                                       "properties": {"claim": {"type": "string"}, "url": {"type": "string"}}}}
SCORE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": list(RUBRIC) + ["reason"],
    "properties": {
        **{k: {"type": "object", "additionalProperties": False, "required": ["points", "evidence"],
               "properties": {"points": {"type": "integer"}, "evidence": EVIDENCE}} for k in RUBRIC},
        "reason": {"type": "string"},
    },
}
SYSTEM = """You score Durham, NC events for a guide to the weekend events residents would regret missing.
Score only from the evidence supplied. Never invent crowds, dates, prices or history.

Rubric (signal, max points, full marks when):
""" + "\n".join(f"- {k} (max {m}): {why}" for k, (m, why) in RUBRIC.items()) + """

Rules:
- A sub-score above zero needs at least one evidence item: a short claim and the URL it came from.
  The URL must be one of the event's sources or a search result URL given below. No evidence means zero.
- Partial evidence earns partial points.
- reason: one sentence, under 20 words, plain and specific, built only from your evidence. No hype words."""
PROMPT = """Today is {today}. Target weekend: {ws} to {we}.

<event>
{event}
</event>

<search_results>
Prior-year coverage:
{track}

Current coverage ({n_domains} independent domains, ticket sellers and social media excluded: {domains}):
{coverage}

Other cities:
{other}
</search_results>"""


def fmt(results: list[dict]) -> str:
    return "\n".join(f"- {r['title']} | {r['url']}\n  {r['content']}" for r in results) or "(none)"


def apply_score(e: dict, res: dict) -> None:
    research = e.get("_research") or {}
    allowed = set(e["sources"]) | {r["url"] for k in ("track_record", "coverage", "other_cities")
                                    for r in research.get(k, [])}
    score, evidence = {}, []
    for k, (cap, _) in RUBRIC.items():
        ev = [x for x in res[k]["evidence"] if x["url"] in allowed]
        pts = max(0, min(cap, int(res[k]["points"]))) if ev else 0
        if res[k]["points"] > 0 and not ev:
            log.info("%s: %s zeroed (no evidence with an allowed URL)", e["id"], k)
        score[k] = pts
        if pts:
            evidence += ev
    score["total"] = sum(score.values())
    e["score"] = {"total": score.pop("total"), **score}
    e["evidence"] = list({(x["claim"], x["url"]): x for x in evidence}.values())
    e["reason"] = res["reason"].strip()
    if len(e["reason"].split()) >= 20:
        log.warning("%s: reason is %d words", e["id"], len(e["reason"].split()))


def plan_reason(e: dict) -> str:
    """Deterministic plan-ahead line from known fields only."""
    t = e["tickets"] or {}
    status = {"limited": "Few tickets left", "sold_out": "Sold out", "available": "Tickets on sale",
              "unknown": "Ticketed; availability not confirmed"}.get(t.get("status"), "Ticketed")
    venue = e["venue"]["name"]
    line = f"{status} for {e['title']}" + (f" at {venue}" if venue and venue != "Unknown venue" else "")
    if t.get("onsale_date"):
        line += f"; on sale {t['onsale_date']}"
    return line + "."


def plan_key(e: dict, today: str):
    t = e["tickets"] or {}
    status, onsale = t.get("status"), t.get("onsale_date")
    return (status == "sold_out",                       # sold out last, flagged by status
            status != "limited",                        # limited first
            not (onsale and onsale >= today), onsale or "",  # then upcoming on-sale dates, soonest first
            e["start"])


async def run(enriched: dict) -> tuple[dict, dict]:
    load_dotenv()
    claude = AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    sem = asyncio.Semaphore(4)
    now = datetime.now(TZ)
    by_id = {e["id"]: e for e in enriched["events"]}
    weekend = [by_id[i] for i in enriched["weekend_ids"]]

    async def score(e):
        r = e.get("_research") or {}
        event = {k: v for k, v in public(e).items() if k not in ("score", "reason", "evidence")}
        if event.get("tickets"):  # checked_at changes every run; leaving it in would defeat the cache
            event["tickets"] = {k: v for k, v in event["tickets"].items() if k != "checked_at"}
        prompt = PROMPT.format(today=now.date(), ws=enriched["weekend_start"], we=enriched["weekend_end"],
                               event=json.dumps(event, indent=1), track=fmt(r.get("track_record", [])),
                               n_domains=len(r.get("coverage_domains", [])),
                               domains=", ".join(r.get("coverage_domains", [])) or "none",
                               coverage=fmt(r.get("coverage", [])), other=fmt(r.get("other_cities", [])))
        res = await claude_json(claude, sem, config.SCORE_MODEL, "high", prompt, SCORE_SCHEMA, system=SYSTEM)
        if res:
            apply_score(e, res)
        else:
            log.warning("%s: not scored", e["id"])
    await asyncio.gather(*(score(e) for e in weekend))

    ranked = sorted((e for e in weekend if (e.get("score") or {}).get("total", 0) >= config.MIN_SCORE),
                    key=lambda e: e["score"]["total"], reverse=True)
    picks, seen = [], set()  # one card per title: a multi-date run shows its best-scoring date only
    for e in ranked:
        t = " ".join(e["title"].lower().split())
        if t not in seen:
            seen.add(t)
            picks.append(e)
    picks = picks[:config.TOP_N]
    log.info("weekend: %d scored, %d at or above %d", len(weekend), len(picks), config.MIN_SCORE)

    today = now.date().isoformat()
    plan = [by_id[i] for i in enriched["plan_ahead_ids"] if by_id[i].get("commitment") == "plan_ahead"]
    for e in plan:
        e.setdefault("reason", plan_reason(e))
        if e.get("_ticket_evidence") and not e.get("evidence"):
            e["evidence"] = [e["_ticket_evidence"]]
    plan.sort(key=lambda e: plan_key(e, today))

    head = {"generated_at": now.isoformat(timespec="seconds"),
            "weekend_start": enriched["weekend_start"], "weekend_end": enriched["weekend_end"]}
    return {**head, "events": [public(e) for e in picks]}, {**head, "events": [public(e) for e in plan]}


def validate(doc: dict, name: str) -> None:
    schema = json.loads(pathlib.Path("schema/event.schema.json").read_text())
    for e in doc["events"]:
        try:
            jsonschema.validate(e, schema)
        except jsonschema.ValidationError as err:
            log.error("%s: %s failed schema: %s", name, e["id"], err.message)


def main() -> tuple[dict, dict]:
    weekend, plan = asyncio.run(run(load(DATA / "enriched.json")))
    validate(weekend, "weekend.json")
    validate(plan, "plan_ahead.json")
    save(DATA / "weekend.json", weekend)
    save(DATA / "plan_ahead.json", plan)
    return weekend, plan


if __name__ == "__main__":
    setup_logging()
    main()
