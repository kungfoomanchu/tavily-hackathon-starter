# Lane 4: agent layer, calendar, integration

`python -m agent.build [--data-dir fixtures]` writes into `web/dist/`:

- `event/<id>.ics`: one per event in `weekend.json` and `plan_ahead.json`
- `weekend.ics`: subscribable feed of this weekend's picks
- `llms.txt` (also lists the unscored `more.json` events): what the site is, how ranking works, data URLs, and this weekend's list

`python -m agent.check [https://deployed-url]` checks a built `web/dist/` (or the live site) for missing pages, missing `.ics` files, time mismatches and stale `generated_at`.

`python -m agent.mcp_server [--local | --base-url URL]` is a read-only MCP server (stdio, standard library only) with `get_events(list, category?, commitment?)` and `get_event(id)`. Add it to Claude Code with `claude mcp add triangle-weekend -- python -m agent.mcp_server`.

Demo checklist and script: [DEMO.md](DEMO.md).

`python run.py [--use-fixtures] [--weekend-start YYYY-MM-DD] [--from N]` runs stages 1 to 6, skips any stage whose module is missing, then runs `validate.py`.

## What other lanes need to know

- **Lane 2:** `run.py` calls `rank.shortlist`, `rank.enrich` and `rank.rank` (edit `STAGES` in `run.py` if your module names differ), passing `--weekend-start YYYY-MM-DD` when given. `DW_WEEKEND_START` is also set in the environment.
- **Lane 3:** `run.py` calls `web.build` first, then `agent.build`, so clearing `web/dist/` is fine. `DW_DATA_DIR` is `fixtures` or `data`. For JSON-LD in the event page `<head>`:

  ```python
  from agent.jsonld import jsonld_script
  env.globals["jsonld_script"] = jsonld_script
  ```
  ```jinja
  {{ jsonld_script(event) | safe }}
  ```
  or add `agent/templates` to the loader and `{% include "jsonld_head.html" %}`.
- Absolute URLs come from `config.SITE_URL`. Set it to the deployed URL.
