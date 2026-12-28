# SPEC: Durham Weekend

A site that tells Durham, NC residents the ten events this weekend they would regret missing, and which upcoming events need tickets now. Events are ranked by evidence of popularity. The site is built to be read by AI agents as well as people.

"Durham Weekend" is a placeholder name. Keep it in one config constant.

## How to use this file

- This file is the source of truth. If code and spec disagree, ask before changing either.
- Four people build in parallel, each with their own Claude Code session. Each session owns one lane (see "Lanes"). Work only inside your lane's folder unless told otherwise.
- `schema/event.schema.json` is the contract between lanes. Treat it as read-only. Never add, rename or remove a field without the team agreeing; propose the change instead.
- Develop against `fixtures/` until the upstream lane delivers real data in `data/`.

## Hackathon brief

Combine Claude's latest model and reasoning with Tavily's real-time web search, extraction and research to turn a local problem into a working solution.

How this project meets it:

- Tavily crawl and extract pull event listings from local calendars.
- Tavily search finds popularity evidence: prior-year coverage, number of outlets listing the event, history in other cities.
- Tavily research (stretch) writes a cited brief for the top three events.
- Claude extracts structured events from messy pages, merges duplicates, classifies planning needs, scores against a rubric, and writes the reason line for each pick.

## Scope

| Priority | Items |
| --- | --- |
| Must | Pipeline from sources to ranked JSON; "This weekend" page with top ten and reasons; `weekend.json`; per-event `.ics` |
| Should | "Plan ahead" page (next six weeks, ticketed); coarse ticket status; `llms.txt`; schema.org JSON-LD; "Copy for agent" button; `weekend.ics` feed |
| Stretch | MCP server; Tavily research briefs for top three; back-test against a past weekend |
| Out | User accounts; personal taste profiles; exact ticket counts; venue star ratings; areas outside Durham (except large Triangle venues on the plan-ahead page) |

## Stack

- Python 3.11+
- `tavily-python` (use `AsyncTavilyClient`)
- `anthropic` SDK
- `jinja2` for static HTML generation
- Output is a static site in `web/dist/`, deployable to any static host
- No client-side rendering. Any JavaScript is limited to the copy button.

Before writing code against `tavily-python` or `anthropic`, check the current SDK docs. Do not rely on remembered signatures.

### Environment

```
TAVILY_API_KEY=...
ANTHROPIC_API_KEY=...
```

Never write keys into code or commit them. Read from the environment.

### Config (`config.py`)

```python
SITE_NAME = "Durham Weekend"
TIMEZONE = "America/New_York"
EXTRACT_MODEL = "claude-sonnet-5-5"   # high-volume extraction; confirm ID is available
SCORE_MODEL = "claude-opus-5-5"       # scoring and reasons; confirm ID is available
SHORTLIST_SIZE = 30
TOP_N = 10
MIN_SCORE = 40
PLAN_AHEAD_DAYS = 42
```

## Repo layout

```
SPEC.md
config.py
schema/event.schema.json      # contract; read-only
fixtures/events.json          # 5 hand-written events, no scores
fixtures/weekend.json         # same 5 with scores, reasons, evidence
fixtures/plan_ahead.json
data/                         # real pipeline output; gitignored cache lives in data/cache/
gather/                       # Lane 1
rank/                         # Lane 2
web/                          # Lane 3 (templates, generator, dist/)
agent/                        # Lane 4 (ics, llms.txt, json-ld, mcp)
run.py                        # runs all stages in order
```

## Pipeline

Each stage reads one JSON file and writes the next. Every stage must be runnable alone.

| Stage | Lane | Reads | Writes |
| --- | --- | --- | --- |
| 1. Gather | 1 | source list | `data/raw_pages.json` |
| 2. Normalize | 1 | `data/raw_pages.json` | `data/events.json` |
| 3. Shortlist | 2 | `data/events.json` | `data/shortlist.json` |
| 4. Enrich | 2 | `data/shortlist.json` | `data/enriched.json` |
| 5. Rank | 2 | `data/enriched.json` | `data/weekend.json`, `data/plan_ahead.json` |
| 6. Build site | 3, 4 | `data/weekend.json`, `data/plan_ahead.json` | `web/dist/` |

### Target weekend

- The weekend is Friday 17:00 through Sunday 23:59, America/New_York.
- Default: if today is Saturday or Sunday, the current weekend; otherwise the coming one.
- Allow an override: `--weekend-start YYYY-MM-DD` (a Friday). Use it for demos and back-tests.

## Event schema

All times are ISO 8601 with the America/New_York offset. Example (values are illustrative):

```json
{
  "id": "durham-holiday-market-2026-12-05",
  "title": "German holiday market",
  "start": "2026-12-05T11:00:00-05:00",
  "end": "2026-12-05T19:00:00-05:00",
  "venue": {"name": "Durham Central Park", "address": "501 Foster St, Durham, NC"},
  "description": "Two-sentence plain summary.",
  "category": "market",
  "tags": ["outdoor", "free", "all-ages"],
  "cost": {"free": true, "min": null, "max": null},
  "commitment": "show_up",
  "tickets": {
    "status": "not_needed",
    "url": null,
    "onsale_date": null,
    "checked_at": "2026-12-12T13:00:00-05:00"
  },
  "recurrence": "annual",
  "edition": 8,
  "sources": ["https://example.org/a", "https://example.org/b"],
  "score": {
    "total": 82,
    "rarity": 25,
    "coverage": 20,
    "track_record": 17,
    "scale": 12,
    "other_cities": 5,
    "venue": 3
  },
  "reason": "Eighth year, listed by four outlets, drew thousands last December.",
  "evidence": [{"claim": "drew thousands last year", "url": "https://example.org/c"}]
}
```

| Field | Allowed values |
| --- | --- |
| `commitment` | `show_up` (walk in), `reserve` (free RSVP, or cheap ticket unlikely to sell out), `plan_ahead` (ticketed, may sell out) |
| `tickets.status` | `not_needed`, `available`, `limited`, `sold_out`, `unknown` |
| `recurrence` | `one_off`, `annual`, `seasonal`, `monthly`, `weekly` |
| `category` | `market`, `festival`, `music`, `theater`, `film`, `food`, `sports`, `talk`, `family`, `outdoors`, `other` |

Rules:

- `id` is a slug of title plus start date. It must be stable across runs.
- `events.json` (Lane 1 output) has no `score`, `reason` or `evidence`. Lane 2 adds them.
- `commitment`, `tickets`, `recurrence`, `category` and `tags` are set by Lane 2's classify step. Lane 1 may fill them when the page states them plainly; otherwise leave `null`.
- If a page does not support a field, use `null` or `unknown`. Never guess.
- Every `evidence` item carries the URL it came from.

Wrapper for `weekend.json` and `plan_ahead.json`:

```json
{
  "generated_at": "2026-12-12T13:00:00-05:00",
  "weekend_start": "2026-12-18",
  "weekend_end": "2026-12-20",
  "events": []
}
```

`events` is sorted best first.

## Lanes

### Lane 1: Gather and normalize (`gather/`)

Owns stages 1 and 2. This lane is on the critical path: deliver a real `data/events.json` from two sources within the first hour, then add sources.

**Gather**

- Source list lives in `gather/sources.py` as a list of `{name, url, method, select_paths?}`.
- `method` is `crawl` or `extract`.
  - Crawl: `crawl(url, instructions="Find pages listing upcoming events with dates", max_depth=2, limit=25, format="markdown")`. Add `select_paths` when events sit under one path.
  - Extract: `extract(urls=[...])` when one calendar page holds everything.
- Output `raw_pages.json`: list of `{source, url, markdown, fetched_at}`.
- Skip and log any source that returns empty content. Do not fail the run.

Candidate sources. Verify each is crawlable before relying on it. Start with five.

| Source | Use |
| --- | --- |
| Durham Central Park | Markets, festivals |
| Discover Durham | Tourism board calendar |
| Triangle on the Cheap | Broad coverage |
| Durham Performing Arts Center | Ticketed shows |
| Carolina Theatre | Film, concerts, comedy |
| Durham Parks and Recreation | City events |
| Durham County Library | Free talks, family events |
| Indy Week | Editorial picks |
| Duke University calendar | Lectures, arts, athletics |
| Lenovo Center, Raleigh | Large concerts; plan-ahead only |

**Normalize**

- One Claude call (`EXTRACT_MODEL`) per page. Input: page markdown, page URL, today's date, timezone. Output: JSON array of events in the schema.
- Drop events with no explicit date. Drop events that ended before today.
- Keep events from today through `PLAN_AHEAD_DAYS` ahead.
- Deduplicate:
  1. Group by start date and normalized venue name.
  2. For each group with more than one entry, ask Claude which entries are the same event.
  3. Merge: keep the clearest title and longest description; union the `sources` lists.
  4. Never merge across different dates.

**Done when**

- `data/events.json` validates against the schema.
- Ten events spot-checked by hand have correct dates.
- No obvious duplicates among events for the target weekend.

### Lane 2: Enrich and rank (`rank/`)

Owns stages 3 to 5. Develop against `fixtures/events.json` until Lane 1 delivers.

**Shortlist**

- From events in the target weekend, keep the top `SHORTLIST_SIZE` by a cheap pre-score: number of `sources`, recurrence (if known), and scale words in the description (festival, annual, market, parade, stages, vendors).
- Also pass through all events in the plan-ahead window that look ticketed.

**Classify** (Claude, `EXTRACT_MODEL`)

- Input: one event plus its page text. Output: `commitment`, `tickets.status`, `tickets.url`, `recurrence`, `edition`, `category`, `tags`.
- For ticketed events, `extract(urls=[ticket_url])` and read status from the text ("sold out", "few tickets left"). Set `tickets.checked_at`.
- Default `plan_ahead` for arenas and performing arts centers unless the page says otherwise.

**Enrich** (Tavily search, shortlisted weekend events only)

| Purpose | Call |
| --- | --- |
| Track record | `search("<title> Durham <previous year>", search_depth="advanced", max_results=5)` |
| Coverage | `search("<title> Durham", start_date=<today>, max_results=10)`; count distinct domains |
| Other cities | `search("<title or act> attendance OR review", exclude_domains=[<local source domains>])`; only for touring acts and franchise formats |

- Run searches concurrently with `AsyncTavilyClient`.
- Pass `include_usage=True`; log credits per stage.

**Score** (Claude, `SCORE_MODEL`)

Claude assigns each sub-score with evidence. Code sums them into `score.total`.

| Signal | Max | Full marks when |
| --- | --- | --- |
| `rarity` | 25 | One-off or annual. Weekly events score near zero. |
| `coverage` | 25 | Listed or written about by four or more independent sites |
| `track_record` | 20 | Prior editions with reported crowds, or several years running |
| `scale` | 15 | Page signals size: street closures, many vendors, multiple stages, large venue |
| `other_cities` | 10 | The act or format drew well elsewhere |
| `venue` | 5 | Venue is a known draw in Durham |

Prompt rules:

- Give Claude today's date and the target weekend.
- A sub-score above zero requires an `evidence` entry whose URL is in the supplied search results or the event's `sources`. No evidence means zero.
- `reason` is one sentence, under 20 words, built only from the evidence.

**Output**

- `weekend.json`: events in the target weekend with `score.total >= MIN_SCORE`, sorted by total, at most `TOP_N`. Fewer than ten is acceptable; do not pad.
- `plan_ahead.json`: events with `commitment == "plan_ahead"` in the next `PLAN_AHEAD_DAYS`, sorted by urgency: `limited` first, then upcoming `onsale_date`, then `start`. Exclude `sold_out`, or keep them flagged at the end.

**Done when**

- Both files validate against the schema.
- Every non-zero sub-score has evidence with a URL.
- Re-running with a warm cache makes zero Tavily calls.

### Lane 3: Human site (`web/`)

Owns the HTML generator and deployment. Develop against `fixtures/weekend.json` and `fixtures/plan_ahead.json`.

| URL | Content |
| --- | --- |
| `/` | "This weekend": ranked cards, then every other event found, by day |
| `/plan-ahead/` | Ticketed events for the next six weeks |
| `/event/<id>/` | Full details, evidence links, score breakdown, source list |
| `/weekend.json`, `/more.json`, `/plan-ahead.json` | Copies of the data files. `more.json` holds the weekend's other events, unscored |

Each event card shows: rank, title, day and time, venue, `reason`, commitment badge, ticket badge with "checked <time>", and buttons.

Buttons:

- **Add to calendar:** links to `/event/<id>.ics` (file produced by Lane 4).
- **Google Calendar:** `https://calendar.google.com/calendar/render?action=TEMPLATE` with `text`, `dates` (UTC, `YYYYMMDDTHHMMSSZ/YYYYMMDDTHHMMSSZ`), `details`, `location`, all URL-encoded.
- **Copy for agent:** copies a plain-text block: title, time, venue, reason, ticket status, and the absolute `/event/<id>/` URL.
- **Buy tickets:** only when `tickets.url` is set.

Requirements:

- All content present in the served HTML. No client-side data fetching.
- Every page shows `generated_at`.
- Mobile-friendly single column. Keep styling simple; one CSS file.
- Lane 4 supplies a `<head>` partial for JSON-LD; include it in the event template.
- Deploy early with fixture data so there is always a working URL.

**Done when**

- `python -m web.build` writes a complete `web/dist/` from either fixtures or `data/`.
- The deployed home page shows real ranked events.

### Lane 4: Agent layer, calendar and demo (`agent/`)

Owns everything machines read, plus integration and the demo. Develop against `fixtures/weekend.json`.

**Calendar**

- `/event/<id>.ics`: one VEVENT per file, with `UID` = event `id` + site domain, `DTSTART`/`DTEND` with `TZID=America/New_York`, `SUMMARY`, `LOCATION`, `DESCRIPTION` (reason plus event URL), `URL`.
- `/weekend.ics`: all top-ten events in one calendar, suitable for subscription.
- If `end` is null, default to start plus two hours.

**Agent files**

- `/llms.txt`: plain text. What the site is, coverage area, how ranking works in two lines, `generated_at`, and absolute URLs for `/weekend.json` and `/plan-ahead.json` with a one-line description of the schema.
- JSON-LD partial: schema.org `Event` with `name`, `startDate`, `endDate`, `location` (`Place` with `name` and `address`), `description`, `url`, and `offers` when ticketed.
- Write these into `web/dist/` as part of the build.

**Integration**

- Own `run.py`, which runs stages 1 to 6 in order with `--weekend-start` and `--use-fixtures` flags.
- Do a full end-to-end run at each checkpoint and report what broke.

**Stretch: MCP server**

- Read-only, two tools over the deployed JSON:
  - `get_events(list: "weekend" | "plan_ahead", category?, commitment?)`
  - `get_event(id)`
- Build only after the JSON endpoints are live.

**Done when**

- A downloaded `.ics` imports correctly into at least one calendar app with the right local time.
- Asking an assistant to read the deployed site returns this weekend's picks from `weekend.json`.

## Shared rules

- **Caching:** cache every Tavily and Claude response on disk under `data/cache/`, keyed by a hash of the request. Check the cache before any call.
- **Credits:** Lanes 1 and 2 share one Tavily budget. Log usage per stage. Enrich only shortlisted events.
- **Failure:** a failed source, search or page must be logged and skipped, never crash the run.
- **Honesty:** no invented dates, crowds, prices or ticket status. Unknown stays unknown.
- **Dates:** always pass today's date into Claude prompts; pages often omit the year.

## Checkpoints

| When | What |
| --- | --- |
| First 20 minutes | Whole team: freeze schema, write fixtures, create repo layout, confirm API keys work |
| About 1 hour | Lane 1 delivers real `events.json` from two sources. Lane 2 switches off fixtures. |
| About 2 hours | Lane 2 delivers real `weekend.json`. Lanes 3 and 4 switch off fixtures. Lane 4 runs end to end. |
| Last 30 minutes | Feature freeze. Rehearse demo against deployed data. |

## Demo script (about two minutes)

1. Problem: "I found a German holiday market in Durham Central Park by walking past it. Nothing told me in advance."
2. Home page: read one reason line, click through to its evidence.
3. Plan ahead: show a ticketed event with status and checked time.
4. Click "Add to calendar" on one event.
5. In Claude: "Look at this site and tell me what I'd like this weekend." Show it reading `weekend.json`.
6. One slide: crawl, normalize, enrich, rank, with the Tavily method named at each stage.

Keep the last good JSON deployed and a screen recording as backup.

## Risks

| Risk | Mitigation |
| --- | --- |
| Wrong or missing dates | Pass today's date; drop undated events; spot-check ten |
| JavaScript-rendered calendars return empty pages | Test each source early; swap out failures |
| Duplicates survive merging | Group by date and venue first; eyeball the top ten |
| Thin evidence for small events | Zero without evidence, so they fall below `MIN_SCORE` |
| Stale ticket status | Show `checked_at`; use `unknown` freely |
| Schema drift between sessions | Schema file is read-only; changes go through the team |
