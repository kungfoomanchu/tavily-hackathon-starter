# Demo runbook (about two minutes)

## Before the demo (last 30 minutes, after feature freeze)

- [ ] `python run.py --from 3` (or a full run), then deploy `web/dist/`
- [ ] `python -m agent.check https://<deployed-url>` prints `0 problem(s)`
- [ ] `config.SITE_URL` is the deployed URL (check a link inside `/llms.txt`)
- [ ] Download one `/event/<id>.ics` and open it in Apple or Google Calendar: local time is right
- [ ] In Claude, rehearse step 5 once against the deployed site
- [ ] Keep a copy of the last good `web/dist/` and a screen recording as backup
- [ ] Pick the event for step 2 (has a strong reason and 2+ evidence links) and the ticketed event for step 3

## Script

1. **Problem (15s).** "I found a German holiday market in Durham Central Park by walking past it. Nothing told me in advance."
2. **Home page (25s).** Read one reason line aloud. Click through to its event page and open one evidence link.
3. **Plan ahead (20s).** Show a ticketed event: ticket status badge and "checked <time>".
4. **Add to calendar (10s).** Click it; the event appears at the right local time.
5. **Agents (30s).** In Claude: "Look at <deployed-url> and tell me what I'd like this weekend."
   It should find `/llms.txt`, then read `/weekend.json`.
   Optional: with the MCP server added (`claude mcp add durham-weekend -- python -m agent.mcp_server`), ask
   "What can I just show up to this weekend?" and it calls `get_events(list="weekend", commitment="show_up")`.
6. **How it works (20s), one slide:**

   | Stage | What happens | Tavily method |
   | --- | --- | --- |
   | Crawl | Pull listings from 8+ Durham calendars | `crawl`, `extract` |
   | Normalize | Claude turns pages into structured, de-duplicated events | |
   | Enrich | Find prior-year coverage, outlet count, other cities | `search` |
   | Rank | Claude scores six signals; every point cites a URL | |

## If something breaks live

- Site down: open the backup `web/dist/` locally (`python -m http.server -d web/dist`) or play the recording.
- Claude can't fetch the site: paste `/llms.txt` contents, or use the MCP server with `--local`.
