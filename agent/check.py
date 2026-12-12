"""Checkpoint smoke test: is the built or deployed site complete and consistent?

    python -m agent.check                          # checks web/dist/
    python -m agent.check https://your-site.app    # checks the deployed site

Checks every file the spec promises, that each weekend event has a page and an .ics,
that .ics start times match the JSON, and that llms.txt and pages show the same generated_at.
Prints one line per problem; exit code 1 if any.
"""
import html
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

from agent.common import ROOT, parse_dt


class Site:
    def __init__(self, target: str | None):
        self.remote = bool(target and target.startswith("http"))
        self.base = target.rstrip("/") if self.remote else pathlib.Path(target or ROOT / "web" / "dist")

    def get(self, path: str) -> str | None:
        """Path like '/event/x/'. Returns text, or None if missing.
        .ics text is unfolded (RFC 5545 wraps long lines); HTML is unescaped so titles compare as plain text."""
        text = self._raw(path)
        if text is None:
            return None
        if path.endswith(".ics"):
            return re.sub(r"\r?\n[ \t]", "", text)
        if path.endswith("/"):
            return html.unescape(text)
        return text

    def _raw(self, path: str) -> str | None:
        if self.remote:
            try:
                with urllib.request.urlopen(self.base + path, timeout=15) as r:
                    text = r.read().decode("utf-8")
            except (urllib.error.URLError, TimeoutError):
                return None
        else:
            p = self.base / path.lstrip("/")
            if path.endswith("/"):
                p = p / "index.html"
            if not p.is_file():
                return None
            text = p.read_text(encoding="utf-8")
        if path.endswith(".ics"):
            return re.sub(r"\r?\n[ \t]", "", text)  # unfold RFC 5545 continuation lines
        if path.endswith("/"):
            return html.unescape(text)  # so titles with ' or & match the JSON
        return text


def ics_start(text: str) -> str | None:
    """Local start stamp: YYYYMMDDTHHMMSS for timed events, YYYYMMDD for all-day ones."""
    m = re.search(r"^DTSTART;(?:TZID=[^:]+|VALUE=DATE):(\d{8}(?:T\d{6})?)", text, re.M)
    return m.group(1) if m else None


def check(target: str | None) -> list[str]:
    site, problems = Site(target), []

    def need(path: str) -> str | None:
        text = site.get(path)
        if text is None:
            problems.append(f"missing {path}")
        return text

    pages = {p: need(p) for p in ("/", "/plan-ahead/", "/llms.txt", "/weekend.ics")}
    lists = {}
    for path in ("/weekend.json", "/plan-ahead.json"):
        if (text := need(path)) is not None:
            try:
                lists[path] = json.loads(text)
            except json.JSONDecodeError as err:
                problems.append(f"{path} is not valid JSON: {err}")

    weekend = lists.get("/weekend.json", {})
    gen = weekend.get("generated_at")
    if gen:
        dt = parse_dt(gen)  # pages may show ISO or a readable form like "Sat Dec 12, 1:59 PM"
        shown = (gen, dt.strftime("%a %b %-d, %-I:%M %p"), dt.strftime("%b %-d, %-I:%M %p"))
        for path in ("/", "/plan-ahead/", "/llms.txt"):
            if pages.get(path) is not None and not any(s in pages[path] for s in shown):
                problems.append(f"{path} does not show generated_at {gen}")

    feed = pages.get("/weekend.ics") or ""
    for e in weekend.get("events", []):
        eid = e.get("id", "?")
        need(f"/event/{eid}/")
        if (ics := need(f"/event/{eid}.ics")) is not None:
            want = parse_dt(e["start"]).strftime("%Y%m%dT%H%M%S")
            got = ics_start(ics) or ""
            if got != want and not (len(got) == 8 and want.startswith(got)):
                problems.append(f"/event/{eid}.ics DTSTART {ics_start(ics)} != JSON start {want}")
        if feed and f"UID:{eid}@" not in feed:
            problems.append(f"/weekend.ics lacks {eid}")
        if pages.get("/") is not None and e.get("title") and e["title"] not in pages["/"]:
            problems.append(f"home page lacks '{e['title']}'")
    for e in lists.get("/plan-ahead.json", {}).get("events", []):
        need(f"/event/{e.get('id')}.ics")
    return problems


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else None
    problems = check(target)
    for p in problems:
        print("FAIL", p)
    print(f"{len(problems)} problem(s) in {target or 'web/dist/'}")
    sys.exit(1 if problems else 0)
