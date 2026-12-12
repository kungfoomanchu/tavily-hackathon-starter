"""Event sources for stage 1. method: 'crawl' or 'extract'.
Checked 2026-12-12 with Tavily extract (advanced): all below returned event listings.
Left out: Triangle on the Cheap (fetch fails), Patch (venues only, no titles),
AllEvents (dates stripped), DPAC crawl (empty; extract of /events works)."""

SOURCES = [
    {"name": "Carolina Theatre", "url": "https://carolinatheatre.org/events/", "method": "extract"},
    {"name": "Durham Performing Arts Center", "url": "https://www.dpacnc.com/events", "method": "extract"},
    {"name": "Discover Durham this week", "url": "https://www.discoverdurham.com/events/things-to-do-in-durham-this-week",
     "method": "extract"},
    {"name": "Discover Durham events", "url": "https://www.discoverdurham.com/events/", "method": "extract"},
    {"name": "Durham Central Park", "url": "https://durhamcentralpark.org/events/", "method": "crawl",
     "select_paths": [r"/upcoming-event/.*", r"/events.*"]},
    {"name": "Durham County Library", "url": "https://durhamcountylibrary.org/events/", "method": "extract"},
    {"name": "Durham Parks and Recreation", "url": "https://www.dprplaymore.org/calendar.aspx", "method": "extract"},
    {"name": "Indy Week", "url": "https://indyweek.com/calendar/", "method": "extract"},
    {"name": "Duke University calendar", "url": "https://calendar.duke.edu/", "method": "extract"},
]
