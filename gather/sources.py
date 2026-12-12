"""Event sources for stage 1. method: 'crawl' or 'extract'.
Checked 2026-12-12 with Tavily: all below returned content.
Triangle on the Cheap (triangleonthecheap.com/events/) failed to fetch; left out."""

SOURCES = [
    {"name": "Carolina Theatre", "url": "https://carolinatheatre.org/events/", "method": "extract"},
    {"name": "Durham Performing Arts Center", "url": "https://www.dpacnc.com/events", "method": "crawl",
     "select_paths": [r"/events.*"]},
    {"name": "Discover Durham", "url": "https://www.discoverdurham.com/events/things-to-do-in-durham-this-week",
     "method": "extract"},
    {"name": "Durham Central Park", "url": "https://durhamcentralpark.org/events/", "method": "crawl",
     "select_paths": [r"/upcoming-event/.*", r"/events.*"]},
    {"name": "Patch Durham", "url": "https://patch.com/north-carolina/durham-nc/calendar", "method": "extract"},
    {"name": "AllEvents Durham weekend", "url": "https://allevents.in/durham-nc/this-weekend", "method": "extract"},
]
