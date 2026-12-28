"""Read-only MCP server over the site's JSON (stdio transport, standard library only).

    python -m agent.mcp_server                 # reads the deployed <SITE_URL>/weekend.json etc.
    python -m agent.mcp_server --local         # reads data/ (or fixtures/) instead
    python -m agent.mcp_server --base-url http://localhost:8000

Register with Claude Code:
    claude mcp add triangle-weekend -- python -m agent.mcp_server

Tools:
    get_events(list: "weekend" | "plan_ahead", category?, commitment?)
    get_event(id)

The protocol is newline-delimited JSON-RPC 2.0 on stdin/stdout; logs go to stderr.
"""
import argparse
import json
import logging
import sys
import time
import urllib.request

import config
from agent.common import LISTS, load_list, resolve_data_dir, site_url

log = logging.getLogger("agent.mcp")

PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
CACHE_SECONDS = 300
CATEGORIES = ["market", "festival", "music", "theater", "film", "food", "sports", "talk", "family", "outdoors", "other"]
COMMITMENTS = ["show_up", "reserve", "plan_ahead"]

TOOLS = [
    {
        "name": "get_events",
        "title": "List ranked events",
        "description": (
            f"Events from {config.SITE_NAME} (the Triangle, NC: Raleigh, Durham, Chapel Hill and nearby). list='weekend' gives this weekend's top picks, best first, "
            "each with a one-line reason, score and evidence URLs. list='more' gives every other event found this weekend, unscored. list='plan_ahead' gives ticketed events in the next "
            "six weeks, most urgent first. Optional filters: category, commitment."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "list": {"type": "string", "enum": list(LISTS)},
                "category": {"type": "string", "enum": CATEGORIES},
                "commitment": {"type": "string", "enum": COMMITMENTS,
                               "description": "show_up = walk in; reserve = free RSVP or cheap ticket; plan_ahead = may sell out"},
            },
            "required": ["list"],
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "get_event",
        "title": "Get one event",
        "description": "Full details for one event by id (as returned by get_events), including score breakdown, evidence and sources.",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


class Store:
    """Loads the two lists from the deployed site or local files, cached for a few minutes."""

    def __init__(self, base_url: str | None, local: bool):
        self.base_url = (base_url or site_url()).rstrip("/")
        self.local = local
        self.cache: dict[str, tuple[float, dict]] = {}

    def get(self, name: str) -> dict:
        hit = self.cache.get(name)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
        data = self._load(name)
        self.cache[name] = (time.monotonic(), data)
        return data

    def _load(self, name: str) -> dict:
        if not self.local:
            url = self.base_url + LISTS[name][1]
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "triangle-weekend-mcp"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    return json.load(r)
            except Exception as err:
                log.warning("fetch %s failed (%s); falling back to local files", url, err)
        return load_list(resolve_data_dir(None), name)


def get_events(store: Store, args: dict) -> dict:
    name = args.get("list")
    if name not in LISTS:
        raise ValueError(f"list must be one of {list(LISTS)}")
    data = store.get(name)
    events = data.get("events") or []
    if cat := args.get("category"):
        events = [e for e in events if e.get("category") == cat]
    if com := args.get("commitment"):
        events = [e for e in events if e.get("commitment") == com]
    return {
        "generated_at": data.get("generated_at"),
        "weekend_start": data.get("weekend_start"),
        "weekend_end": data.get("weekend_end"),
        "count": len(events),
        "events": events,
    }


def get_event(store: Store, args: dict) -> dict:
    eid = args.get("id")
    for name in LISTS:
        data = store.get(name)
        for e in data.get("events") or []:
            if e.get("id") == eid:
                return {"generated_at": data.get("generated_at"), "event": e}
    raise ValueError(f"no event with id {eid!r}; call get_events to see ids")


HANDLERS = {"get_events": get_events, "get_event": get_event}


def handle(store: Store, msg: dict) -> dict | None:
    """Return a JSON-RPC response, or None for notifications."""
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if mid is None:  # notification (e.g. notifications/initialized): no reply
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "triangle-weekend", "title": config.SITE_NAME, "version": "0.1.0"},
            "instructions": f"Read-only access to {config.SITE_NAME}'s ranked events. Times are {config.TIMEZONE}.",
        })
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        fn = HANDLERS.get(params.get("name"))
        if fn is None:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {params.get('name')!r}"}}
        try:
            result = fn(store, params.get("arguments") or {})
            return ok({"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                       "structuredContent": result, "isError": False})
        except Exception as err:  # tool errors go back to the model, not as protocol errors
            return ok({"content": [{"type": "text", "text": str(err)}], "isError": True})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def serve(store: Store) -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            reply = handle(store, msg)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", help=f"site to read (default: config.SITE_URL = {config.SITE_URL})")
    ap.add_argument("--local", action="store_true", help="read data/ or fixtures/ instead of the deployed site")
    a = ap.parse_args()
    serve(Store(a.base_url, a.local))
