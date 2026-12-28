"""Offline tests for the calendar parser, area filter, shortlist, full weekend list and page dates.
Run: uv run python -m unittest"""
import asyncio
import os
import tempfile
import time
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from gather import cache, gather, normalize, totc
from gather.area import area, in_triangle, town
from gather.normalize import merge_obvious, to_event
from rank import more, shortlist
from rank.common import TZ, collapse_repeats
from web.build import decorate

DAY_PAGE = """## Friday, December 18, 2026

### [Free Santa photos](https://triangleonthecheap.com/santa/)

**All Day** | **FREE** | Bass Pro Shops, multiple locations

### [Durham Foodie Fare](https://triangleonthecheap.com/foodie/)

5:30 pm to 9:30 pm | **FREE** | Durham Central Park

### [Lantern Festival (price varies)](https://triangleonthecheap.com/lantern/)

6:00 pm to 10:00 pm | Koka Booth Amphitheatre

### [Pub Karaoke [21+]](https://triangleonthecheap.com/pub/)

10:00 pm to 1:00 am | $5.00-10.00 | West 94th Street Pub, Durham

[Thursday, December 17](https://triangleonthecheap.com/events/view-date/12-17-2026/?)

## Primary Sidebar
"""
TABLE_PAGE = """## Tuesday, December 29, 2026

| Event | Time | Price | Location |
| --- | --- | --- | --- |
| [Business Crawl](https://triangleonthecheap.com/k/) | **All Day** |  |  |
| [DJ Night](https://triangleonthecheap.com/g/) | 7:00 pm to 9:00 pm | **FREE** | Gizmo Brew Works, Durham |
"""


def ev(title, start, venue="Durham Central Park", end=None, sources=("https://a.org/x",), **kw):
    return {"id": f"{title.lower().replace(' ', '-')}-{start[:10]}", "title": title, "start": start + ":00-05:00",
            "end": end and end + ":00-05:00", "venue": {"name": venue, "address": None}, "sources": list(sources),
            "description": None, "recurrence": None, "category": None, "cost": {"free": True, "min": None, "max": None},
            "tickets": None, **kw}


class Calendar(unittest.TestCase):
    def test_reads_every_listing_with_time_price_and_venue(self):
        got = totc.parse(DAY_PAGE)
        self.assertEqual([e["title"] for e in got],
                         ["Free Santa photos", "Durham Foodie Fare", "Lantern Festival (price varies)", "Pub Karaoke [21+]"])
        foodie, lantern, pub = got[1], got[2], got[3]
        self.assertEqual((foodie["start"], foodie["end"]), ("2026-12-18T17:30:00-05:00", "2026-12-18T21:30:00-05:00"))
        self.assertTrue(foodie["free"])
        self.assertEqual(lantern["venue_name"], "Koka Booth Amphitheatre")
        self.assertIsNone(lantern["free"])
        self.assertEqual((pub["price_min"], pub["price_max"], pub["free"]), (5.0, 10.0, False))
        self.assertEqual(pub["end"], "2026-12-19T01:00:00-05:00")  # past midnight
        self.assertTrue(got[0]["all_day"])

    def test_reads_table_layout(self):
        got = totc.parse(TABLE_PAGE)
        self.assertEqual([e["title"] for e in got], ["Business Crawl", "DJ Night"])
        self.assertIsNone(got[0]["venue_name"])
        self.assertEqual(got[1]["start"], "2026-12-29T19:00:00-05:00")

    def test_only_triangle_listings_become_events(self):
        now = datetime(2026, 12, 17, tzinfo=TZ)
        page = {"url": "https://triangleonthecheap.com/events/view-date/12-18-2026"}
        got = [e["title"] for r in totc.nearby(totc.parse(DAY_PAGE)) if (e := to_event(r, page, now))]
        self.assertEqual(got, ["Durham Foodie Fare", "Lantern Festival (price varies)", "Pub Karaoke [21+]"])


class Area(unittest.TestCase):
    def test_towns(self):
        for place, want in [
            ("Der Nachbar, 4916 Hillsborough Road, Durham, NC", "Durham"),
            ("The Durham, 315 E Chapel Hill Street, Durham, NC", "Durham"),
            ("Trophy, 1 Durham Road, Raleigh", "Raleigh"), ("Koka Booth Amphitheatre", "Cary"),
            ("Oaklyn Springs Brewery, Fuquay-Varina", "Fuquay-Varina"), ("Fletcher Hall, Carolina Theatre", "Durham"),
            ("Steel String Brewery, Pluck Farm (Mebane)", "Mebane"), ("100 Fayetteville Street, Raleigh", "Raleigh"),
            ("Taylor's Wine Shop", None), ("", None),
        ]:
            self.assertEqual(town(place), want, place)

    def test_outside_the_triangle(self):
        for place, want in [
            ("Contentnea Fire Department, Wilson", False), ("Bass Pro Shops, multiple locations", False),
            ("North Carolina Zoo", False), ("Virtual", False), ("Wilson Library, Chapel Hill", True),
            ("Sir Walter Coffee, Fayetteville Street", None), ("Unknown venue", None),
        ]:
            self.assertIs(in_triangle(place), want, place)

    def test_every_town_has_an_area(self):
        self.assertEqual(area("Carrboro"), "Chapel Hill and Orange")
        self.assertIsNone(area(None))


class Dedup(unittest.TestCase):
    def test_same_title_at_two_bars_stays_two_events(self):
        async def no_claude(*a, **k):
            return None
        a = ev("Open Mic Night", "2026-12-18T19:00", venue="Speakeasy, Carrboro")
        b = ev("Open Mic Night", "2026-12-18T19:00", venue="Slims, Raleigh")
        with mock.patch.object(normalize, "claude_tool", no_claude):
            got = asyncio.run(normalize.dedup(None, None, [a, b, dict(a)]))
        self.assertEqual({e["venue"]["name"] for e in got}, {"Speakeasy, Carrboro", "Slims, Raleigh"})
        self.assertEqual(len({e["id"] for e in got}), 2)


class Repeats(unittest.TestCase):
    def test_a_run_takes_one_slot_and_keeps_its_dates(self):
        a, b = ev("Weird Windows", "2026-12-18T17:00"), ev("Weird Windows", "2026-12-19T17:00")
        other = ev("Weird Windows", "2026-12-19T17:00", venue="Elsewhere")
        got = collapse_repeats([b, a, other])
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0]["id"], a["id"])
        self.assertEqual(got[0]["dates"], [a["start"], b["start"]])
        self.assertNotIn("dates", got[1])
        self.assertNotIn("dates", a)  # input untouched

    def test_days_inside_a_run_are_not_extra_dates(self):
        run = ev("Lights", "2026-11-19T17:30", end="2027-01-02T21:00")
        self.assertEqual(collapse_repeats([run, ev("Lights", "2026-12-18T17:30")]), [run])

    def test_same_listing_from_two_pages_merges_without_claude(self):
        a = ev("The Blank Canvas Art Show", "2026-12-18T18:00", venue="The Daily Beer Bar, Durham")
        b = ev("Art Show: The Blank Canvas", "2026-12-18T18:00", venue="The Daily Beer Bar, Durham", sources=["https://b.org/y"])
        c = ev("Open Mic", "2026-12-18T18:00", venue="The Daily Beer Bar, Durham")
        got = merge_obvious([a, b, c])
        self.assertEqual(len(got), 2)
        self.assertEqual(sorted(len(e["sources"]) for e in got), [1, 2])

    def test_unknown_venues_never_merge_on_title(self):
        a = ev("Holiday Concert", "2026-12-18T18:00", venue="Unknown venue")
        b = ev("Holiday Concert Two", "2026-12-18T20:00", venue="Unknown venue")
        self.assertEqual(len(merge_obvious([a, b])), 2)

    def test_different_showtimes_stay_separate(self):
        a = ev("Holiday Lights Tour", "2026-12-18T10:00")
        b = ev("Holiday Lights Tour Kids", "2026-12-18T18:00")
        self.assertEqual(len(merge_obvious([a, b])), 2)


class Shortlist(unittest.TestCase):
    now = datetime(2026, 12, 14, 9, tzinfo=TZ)

    def test_two_links_on_one_site_count_as_one_source(self):
        one = ev("A", "2026-12-19T10:00", sources=["https://www.a.org/1", "https://a.org/2"])
        two = ev("B", "2026-12-19T10:00", sources=["https://a.org/1", "https://b.org/2"])
        self.assertGreater(shortlist.prescore(two), shortlist.prescore(one))

    def test_bar_fixtures_rank_below_one_time_events(self):
        self.assertGreater(shortlist.prescore(ev("Black Nativity", "2026-12-19T19:30")),
                           shortlist.prescore(ev("Karaoke Night", "2026-12-19T19:30")))

    def test_out_of_area_and_repeat_dates_do_not_use_slots(self):
        events = [ev("Santa", "2026-12-19T00:00", venue="Bass Pro Shops, multiple locations"),
                  ev("Windows", "2026-12-18T17:00"), ev("Windows", "2026-12-19T17:00")]
        out = shortlist.build(events, "2026-12-18", self.now)
        self.assertEqual(out["weekend_ids"], ["windows-2026-12-18"])
        self.assertEqual(len(out["events"][0]["dates"]), 2)


class More(unittest.TestCase):
    def test_lists_the_rest_of_the_weekend_once(self):
        events = [ev("Pick", "2026-12-18T17:00"), ev("Pick", "2026-12-19T17:00"),
                  ev("Yoga", "2026-12-19T09:00"), ev("Yoga", "2026-12-20T09:00"),
                  ev("Early", "2026-12-18T10:00", end="2026-12-18T11:00"), ev("Later", "2026-12-26T10:00"),
                  ev("Santa", "2026-12-19T00:00", venue="PetSmart (multiple locations)")]
        weekend = {"generated_at": None, "weekend_start": "2026-12-18", "weekend_end": "2026-12-20",
                   "events": [{**events[0], "title": "PICK"}]}
        out = more.build(events, weekend)
        self.assertEqual([e["title"] for e in out["events"]], ["Yoga"])
        self.assertEqual(out["weekend_start"], "2026-12-18")


class Dates(unittest.TestCase):
    def test_running_event_shows_through_date_not_opening_date(self):
        run = ev("Lights", "2026-11-19T17:30", end="2027-01-02T21:00")
        d = decorate(run, datetime(2026, 12, 18))
        self.assertEqual(d["when"], "Through Sat Jan 2")
        self.assertEqual(d["date_day"], "18")

    def test_other_dates_are_named(self):
        e = ev("Windows", "2026-12-18T17:00", dates=["2026-12-18T17:00:00-05:00", "2026-12-19T17:00:00-05:00"])
        self.assertEqual(decorate(e)["when"], "Fri Dec 18, 5 PM; also Sat Dec 19")

    def test_ends_at_covers_the_last_date(self):
        e = ev("Windows", "2026-12-18T17:00", dates=["2026-12-18T17:00:00-05:00", "2026-12-19T17:00:00-05:00"])
        self.assertEqual(decorate(e)["ends_at"], "2026-12-19T19:00:00-05:00")
        self.assertEqual(decorate(ev("Day", "2026-12-18T00:00"))["ends_at"], "2026-12-18T23:59:59-05:00")
        self.assertEqual(decorate(ev("Run", "2026-12-08T00:00", end="2026-12-13T00:00"))["ends_at"],
                         "2026-12-13T23:59:59-05:00")


class Cache(unittest.TestCase):
    def test_old_web_pages_expire_but_claude_answers_do_not(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cache, "ROOT", Path(d)):
            for kind in ("tavily", "claude"):
                cache.put(kind, {"q": 1}, {"ok": True})
                self.assertEqual(cache.get(kind, {"q": 1}), {"ok": True})
                old = time.time() - 3 * 86400
                os.utime(cache._path(kind, {"q": 1}), (old, old))
            self.assertIsNone(cache.get("tavily", {"q": 1}))
            self.assertEqual(cache.get("claude", {"q": 1}), {"ok": True})


class CalendarDays(unittest.TestCase):
    def test_a_day_without_its_list_is_retried_reported_and_not_cached(self):
        calls = []

        class Client:
            async def extract(self, urls, **kw):
                calls.append(urls[0])
                ok = urls[0].endswith("ok") or urls[0].endswith("slow/")
                return {"results": [{"url": urls[0], "raw_content": DAY_PAGE if ok else "## Sunday, January 3, 2027"}]}

        async def no_wait(_):
            pass
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cache, "ROOT", Path(d)), \
                mock.patch.object(gather.asyncio, "sleep", no_wait):
            run = lambda: asyncio.run(gather.calendar_days(Client(), {"name": "t"}, ["d/ok", "d/slow", "d/bad"]))
            (resp,), _ = run()
            self.assertEqual([r["url"] for r in resp["results"]], ["d/ok", "d/slow/"])
            self.assertEqual(resp["failed_results"], [{"url": "d/bad"}])
            calls.clear()
            run()
            self.assertIn("d/bad", calls)
            self.assertNotIn("d/ok", calls)


class Feed(unittest.TestCase):
    def test_reads_both_feed_layouts(self):
        for line in ("### [Kwanzaa Fest](https://t.com/k/)", "The post [Kwanzaa Fest](https://t.com/k/) appeared first on [T](https://t.com)."):
            self.assertEqual(gather.FEED_ITEM.findall(line), [("Kwanzaa Fest", "https://t.com/k/")])


class DayUrls(unittest.TestCase):
    def test_weekend_days(self):
        self.assertEqual(totc.day_urls(date(2027, 1, 1))[0],
                         "https://triangleonthecheap.com/events/view-date/01-01-2027")
        self.assertEqual(len(totc.day_urls(date(2027, 1, 1))), 3)


if __name__ == "__main__":
    unittest.main()
