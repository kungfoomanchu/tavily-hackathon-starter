"""Is a place in Durham? Works on the venue text alone, so it needs no API call."""
import re

TOWNS = (r"Raleigh|Cary|Chapel Hill|Carrboro|Apex|Wake Forest|Holly Springs|Knightdale|Garner|Clayton|Pittsboro"
         r"|Hillsborough|Wendell|Willow Spring|Nashville|Morrisville|Fuquay|Zebulon|Mebane|New Hill|Rolesville"
         r"|Smithfield|Wilson|Franklinton|Louisburg|Sanford|Burlington|Bynum|Fayetteville|Greensboro")
# "315 E Chapel Hill Street" is a street in Durham, not a place in Chapel Hill (and "Durham Road" the reverse).
STREET = re.compile(rf"\b(?:{TOWNS}|Durham)\s+(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Highway|Hwy|Drive|Dr|Pike)\b", re.I)
DURHAM = re.compile(r"\bDurham\b|\bRTP\b|\bDPAC\b|Research Triangle Park|Fletcher Hall|Carolina Theat(?:re|er)|Duke University"
                    r"|Duke Gardens|Nasher Museum|Museum of Life|American Tobacco|Brightleaf|Golden Belt|Southpoint", re.I)
OUTSIDE = re.compile(rf"\b(?:{TOWNS})\b|(?:multiple|participating) locations|Koka Booth|NC State Fairgrounds"
                     r"|New Hope Valley Railway|Leland Little|Lenovo Center|North Carolina Zoo", re.I)


def in_durham(place: str | None) -> bool | None:
    """True, False, or None when the text does not say. Chains with many locations count as outside."""
    text = STREET.sub(" ", place or "")
    if DURHAM.search(text):
        return True
    return False if OUTSIDE.search(text) else None


def event_in_durham(event: dict) -> bool | None:
    venue = event.get("venue") or {}
    return in_durham(", ".join(p for p in (venue.get("name"), venue.get("address")) if p))
