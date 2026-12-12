"""Event sources for stage 1. method: 'crawl', 'extract' or 'feed'.
Checked 2026-12-12 with Tavily extract (advanced): all below returned event listings.
Triangle on the Cheap: /events/ and the homepage fail to fetch, so read its RSS feed and extract the posts.
Left out: Patch (venues only, no titles),
AllEvents (dates stripped), Duke calendar (JS-rendered, empty grid), DPAC crawl (empty; extract of /events works)."""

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
    {"name": "Triangle on the Cheap", "url": "https://triangleonthecheap.com/feed", "method": "feed",
     # skip posts whose title places them in another town, plus shopping deals; the rest are extracted
     "skip_titles": r"\b(Raleigh|Cary|Chapel Hill|Carrboro|Apex|Wake Forest|Holly Springs|Knightdale|Garner|Clayton"
                    r"|Pittsboro|Hillsborough|Wendell|Willow Spring|Nashville|Morrisville|Fuquay|Zebulon|Mebane)\b"
                    r"|\b(deal|% off|gift card|sale|AARP|Chewy|HOKA|Burger King|Krispy Kreme|Petco|PetSmart|Lowe.s)\b",
     },
]
