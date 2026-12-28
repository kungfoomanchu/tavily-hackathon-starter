"""Disk cache for Tavily and Claude responses: data/cache/<kind>/<sha256>.json.
Shared helper; Lane 2 can import it too."""
import hashlib, json, pathlib, time

ROOT = pathlib.Path(__file__).resolve().parent.parent / "data" / "cache"
MAX_AGE = {"tavily": 12 * 3600}  # web pages change: a later run must fetch them again. Claude answers keep.


def _path(kind: str, request: dict) -> pathlib.Path:
    key = hashlib.sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()
    return ROOT / kind / f"{key}.json"


def get(kind: str, request: dict):
    p = _path(kind, request)
    if not p.exists() or time.time() - p.stat().st_mtime > MAX_AGE.get(kind, float("inf")):
        return None
    return json.loads(p.read_text())


def drop(kind: str, request: dict) -> None:
    _path(kind, request).unlink(missing_ok=True)


def put(kind: str, request: dict, response) -> None:
    p = _path(kind, request)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(response, default=str))
