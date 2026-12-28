"""Is a place in the Triangle, and in which town? Works on the venue text alone, so it needs no API call."""
import re

# Shown as the page's town filter, in this order.
AREAS = {
    "Raleigh": ["Raleigh"],
    "Durham": ["Durham"],
    "Chapel Hill and Orange": ["Chapel Hill", "Carrboro", "Hillsborough", "Mebane", "Pittsboro", "Bynum"],
    "Cary and Apex": ["Cary", "Apex", "Morrisville", "Holly Springs", "Fuquay-Varina", "New Hill", "Willow Spring"],
    "North and east Wake": ["Wake Forest", "Rolesville", "Knightdale", "Wendell", "Zebulon", "Garner", "Clayton", "Smithfield"],
}
# Well-known places whose listings often leave the town out.
VENUES = {
    "Durham": r"\bRTP\b|\bDPAC\b|Research Triangle Park|Fletcher Hall|Carolina Theat(?:re|er)|Duke University|Duke Gardens"
              r"|Nasher Museum|Museum of Life|American Tobacco|Brightleaf|Golden Belt|Southpoint|Motorco|Eno River State Park",
    "Raleigh": r"NC State Fairgrounds|Lenovo Center|Martin Marietta Center|North Carolina Museum of (?:Art|History|Natural)"
               r"|\bNCMA\b|Red Hat Amphitheat|Marbles Kids|JC Raulston|Pullen Park|Dorothea Dix|Moore Square|Umstead",
    "Cary": r"Koka Booth|Booth Amphitheat|\bFenton\b",
    "Chapel Hill": r"Ackland Art|Memorial Hall at UNC|Dean Smith Center|Kenan Stadium",
    "Carrboro": r"Cat.s Cradle",
    "Hillsborough": r"Leland Little|Burwell School",
    "New Hill": r"New Hope Valley Railway",
    "Bynum": r"Haw River Ballroom",
}
FAR = (r"Wilson|Nashville|Franklinton|Louisburg|Sanford|Burlington|Fayetteville|Greensboro|Winston-Salem|Charlotte"
       r"|Asheville|Wilmington|Mount Olive|Goldsboro|Rocky Mount|Asheboro")
TOWNS = [t for towns in AREAS.values() for t in towns]
# "315 E Chapel Hill Street, Durham" is not in Chapel Hill, and "Fayetteville Street" is not in Fayetteville.
STREET = re.compile(rf"\b(?:{'|'.join(TOWNS)}|{FAR})\s+(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Highway|Hwy|Drive|Dr|Pike)\b", re.I)
TOWN = re.compile(rf"\b({'|'.join(TOWNS)}|Fuquay)\b", re.I)
NOWHERE = re.compile(rf"\b(?:{FAR})\b|(?:multiple|participating) locations|\bvirtual\b|North Carolina Zoo", re.I)


def town(place: str | None) -> str | None:
    """The Triangle town a venue is in. The last one named wins: "Lonerider Wake Forest, Raleigh" is in Raleigh."""
    text = STREET.sub(" ", place or "")
    if named := TOWN.findall(text):
        last = named[-1].lower()
        return next(t for t in TOWNS if t.lower().startswith(last))
    return next((t for t, venues in VENUES.items() if re.search(venues, text, re.I)), None)


def in_triangle(place: str | None) -> bool | None:
    """True, False, or None when the text does not say. Chains with many locations count as outside."""
    if town(place):
        return True
    return False if NOWHERE.search(STREET.sub(" ", place or "")) else None


def place(event: dict) -> str:
    venue = event.get("venue") or {}
    return ", ".join(p for p in (venue.get("name"), venue.get("address")) if p)


def event_town(event: dict) -> str | None:
    return town(place(event))


def event_in_triangle(event: dict) -> bool | None:
    return in_triangle(place(event))


def area(town_name: str | None) -> str | None:
    return next((a for a, towns in AREAS.items() if town_name in towns), None)
