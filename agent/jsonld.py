"""schema.org Event JSON-LD for the <head> of each event page.

Lane 3 usage (jinja2):
    from agent.jsonld import jsonld_script
    env.globals["jsonld_script"] = jsonld_script
    # in the event template's <head>:
    {{ jsonld_script(event) | safe }}
or include the ready-made partial agent/templates/jsonld_head.html with `event` in scope.
"""
import json

from agent.common import event_url

AVAILABILITY = {
    "available": "https://schema.org/InStock",
    "limited": "https://schema.org/LimitedAvailability",
    "sold_out": "https://schema.org/SoldOut",
}


def event_jsonld(event: dict) -> dict:
    venue = event.get("venue") or {}
    place = {"@type": "Place", "name": venue.get("name")}
    if venue.get("address"):
        place["address"] = venue["address"]
    data = {
        "@context": "https://schema.org",
        "@type": "Event",
        "name": event["title"],
        "startDate": event["start"],
        "location": place,
        "url": event_url(event["id"]),
    }
    if event.get("end"):
        data["endDate"] = event["end"]
    if desc := event.get("description") or event.get("reason"):
        data["description"] = desc
    cost = event.get("cost") or {}
    if cost.get("free") is True:
        data["isAccessibleForFree"] = True
    tickets = event.get("tickets") or {}
    if tickets.get("url"):  # "offers when ticketed"; only fields we actually know
        offer = {"@type": "Offer", "url": tickets["url"]}
        if tickets.get("status") in AVAILABILITY:
            offer["availability"] = AVAILABILITY[tickets["status"]]
        if cost.get("min") is not None:
            offer["price"] = cost["min"]
            offer["priceCurrency"] = "USD"
        if tickets.get("onsale_date"):
            offer["validFrom"] = tickets["onsale_date"]
        data["offers"] = offer
    return data


def jsonld_script(event: dict) -> str:
    """A complete <script> tag, safe to drop into HTML (no '</script>' breakout)."""
    body = json.dumps(event_jsonld(event), ensure_ascii=False, indent=2)
    body = body.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">\n{body}\n</script>'
