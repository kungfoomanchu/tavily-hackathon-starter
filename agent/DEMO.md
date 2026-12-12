# Demo runbook (about two minutes, live)

Live site: https://kungfoomanchu.github.io/tavily-hackathon-starter/
Data on the site: weekend of Fri Dec 18 to Sun Dec 20, generated Dec 12 13:59.

## Approach

Demo everything **live on the deployed site**, plus one live Claude moment. Do **not** run a fresh crawl on
stage (several minutes, spends credits, can fail on a flaky source). The live parts are cheap and reliable:

| Live moment | Why it is safe |
| --- | --- |
| Clicking through the real site | Static files on GitHub Pages; nothing to break |
| Claude reading the site from a prompt | Reads `/llms.txt` and `/weekend.json`; the agent story judges care about |
| Optional: MCP tool call in Claude Code | Local, standard library, falls back to local data if the network fails |

Backup: a screen recording of the full run, and `python -m http.server -d web/dist 8000` locally.

## Picks (from the real data)

| Step | Event | Why |
| --- | --- | --- |
| 2 Reason + evidence | **Weird Windows** (#3, score 56) | Storefront art you only find by walking past: mirrors the opening story. 4 sources, 12 evidence links (INDY, Durham Magazine, Discover Durham) |
| 2 alt | **A Christmas Carol** (#1, score 77) | Top score, 50-plus-year run, 12 evidence links |
| 3 Plan ahead | **The Bodyguard** | Ticket status `limited`, checked Dec 12 1:58 PM, closes Dec 13: real urgency |
| 4 Add to calendar | **The Ben Rector Christmas Tour**, Fri Dec 18 7:30 PM | A clean timed event; imports as one evening slot |

Avoid in the demo: FestiBull of Lights (runs Nov 19 to Jan 2, so its Google Calendar link is a 44-day block)
and the Bass Pro Shops Santa event (Cary and Garner stores, outside Durham).

## Script

1. **Problem (15s).** "I found a German holiday market in Durham Central Park by walking past it. Nothing told me in advance."
2. **Home page (25s).** "Here are next weekend's picks, ranked by evidence, not ads." Read the Weird Windows reason aloud, open
   its page, point at the score breakdown, click one evidence link.
3. **Plan ahead (20s).** The Bodyguard: "limited", checked today at 1:58 PM, closes tomorrow. "This page tells you what to book now."
4. **Add to calendar (10s).** Ben Rector: click "Add to calendar"; it lands on Friday at 7:30 PM.
5. **Agents (30s).** In Claude, type:
   > Look at https://kungfoomanchu.github.io/tavily-hackathon-starter/ and tell me what I'd like next weekend. I like live music and don't want to buy tickets far in advance.

   It reads `/llms.txt`, then `/weekend.json`, and answers with cited picks. Optional, in Claude Code with the MCP server:
   `claude mcp add durham-weekend -- python -m agent.mcp_server`, then
   > What can I just walk into next weekend without tickets?

   It calls `get_events(list="weekend", commitment="show_up")`.
6. **How it works (20s), one slide:**

   | Stage | What happens | Tavily method |
   | --- | --- | --- |
   | Crawl | Pull listings from 9 Durham sources | `crawl`, `extract` |
   | Normalize | Claude turns 166 raw events into structured, de-duplicated ones | |
   | Enrich | Prior-year coverage, outlet count, ticket pages | `search`, `extract` |
   | Rank | Claude scores six signals; every point cites a URL | |

## Checklist (last 30 minutes)

- [ ] Live site loads (not 404). If it is, GitHub repo Settings → Pages → Deploy from branch `gh-pages`, folder `/ (root)`
- [ ] `python -m agent.check https://kungfoomanchu.github.io/tavily-hackathon-starter` prints `0 problem(s)`
- [ ] Rehearse step 5 once in the same Claude account you will demo from
- [ ] Download the Ben Rector `.ics` on the demo laptop and confirm Friday 7:30 PM
- [ ] Record the backup video; open all tabs in order before going on stage
- [ ] Feature freeze: no deploys in the last 30 minutes
