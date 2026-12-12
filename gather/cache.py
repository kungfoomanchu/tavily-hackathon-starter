"""Disk cache for Tavily and Claude responses: data/cache/<kind>/<sha256>.json.
Shared helper; Lane 2 can import it too."""
import hashlib, json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent / "data" / "cache"


def _path(kind: str, request: dict) -> pathlib.Path:
    key = hashlib.sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()
    return ROOT / kind / f"{key}.json"


def get(kind: str, request: dict):
    p = _path(kind, request)
    return json.loads(p.read_text()) if p.exists() else None


def put(kind: str, request: dict, response) -> None:
    p = _path(kind, request)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(response, default=str))
