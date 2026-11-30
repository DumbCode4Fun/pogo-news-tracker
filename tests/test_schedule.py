"""Event pages, the checks that compare them with the calendar feed, and past events."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

from tracker import backfill, events, leekpage, officialpage, run, schedule, storage
from tracker import model as m
from tracker.sources import Context, eventpages, official

from . import samples

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)
NEWS = "https://pokemongo.com/news/"
LEEK = "https://leekduck.com/events/"


def block(heading, *paragraphs):
    return f'<div><h2 class="x">{heading}</h2><div>{"".join(paragraphs)}</div></div>'


WINDOW = ("<p>Tuesday, November 24, at 10:00 a.m. to Monday, November 30, 2026, "
          "at 8:00 p.m. local time </p>")
TWILIGHT = "<html><script>var a = '<p>x</p>';</script><body>" + block(
    "Twilight Wishes", WINDOW) + block(
    "Raids", "<p>The following Pok&eacute;mon will appear in raids.</p>",
    "<p><strong>One-Star Raids</strong><br>Pikachu wearing a sun crown*</p>",
    "<p><strong>Mega Raids</strong><br>Mega Beedrill*<br>Mega Houndoom*<br>Mega Sableye*"
    "<br/>Mega Manectric*</p>",
    "<p><strong>Five-Star Raids</strong> **<br>Latias*</p>",
) + block("GO Pass", "<p>From Tuesday, December 1, at 10:00 a.m. to Wednesday, December 2, "
          "2026, at 8:00 p.m. local time, a pass is available.</p>") + "</body></html>"


def leek_page(title, kind, *rows):
    return (f'<h1 class="page-title">{title} </h1><div class="page-tags">'
            f'<div class="tag {kind}">K</div></div><section class="event-schedule">'
            + "".join(f'<div class="schedule-row" data-segment {row}></div>' for row in rows)
            + "</section>")


def feed(ident, title, kind, start, end, summary=""):
    item = m.make_item("scrapedduck", ident, title, f"{LEEK}{ident}/", m.OFFICIAL, m.RAIDS,
                       summary=summary, event={"start": start, "end": end, "type": kind})
    return dict(item, date="2026-11-29T12:00:00Z", first_seen="2026-11-29T12:00:00Z")


def post(slug, title="News", when="2026-11-02T18:00:00Z"):
    item = m.make_item("official", f"/news/{slug}", title, NEWS + slug, m.OFFICIAL, m.EVENTS)
    return dict(item, published=when, date=when, first_seen=when)


METAGROSS = ("metagross", "Mega Metagross in Mega Raids", "raid-battles",
             "2026-11-25T06:00:00.000", "2026-12-01T22:00:00.000", "Bosses: Mega Metagross")


def pages(url=NEWS + "twilight", html=TWILIGHT):
    return {"official": {url: officialpage.parse(html, date(2026, 11, 2))}, "leekduck": {}}


class OfficialPage(unittest.TestCase):
    def test_window_and_raids(self):
        found = officialpage.parse(TWILIGHT, date(2026, 11, 2))
        self.assertEqual({"name": "Twilight Wishes", "start": "2026-11-24T10:00",
                          "end": "2026-11-30T20:00"}, found["window"])
        tiers = {t["tier"]: t for t in found["raids"]}
        self.assertEqual(["Mega Beedrill", "Mega Houndoom", "Mega Sableye", "Mega Manectric"],
                         tiers["mega"]["bosses"])
        self.assertFalse(tiers["mega"]["own_dates"])
        self.assertTrue(tiers["five"]["own_dates"], "a footnote gives these other dates")

    def test_dates_among_the_bosses_mean_other_dates(self):
        page = block("Raids", "<p><strong>Mega Raids</strong><br><strong>September 8–"
                     "September 15</strong><br>Mega Beedrill*</p>")
        [tier] = officialpage.parse(page, date(2026, 9, 1))["raids"]
        self.assertEqual((["Mega Beedrill"], True), (tier["bosses"], tier["own_dates"]))

    def test_date_wordings(self):
        published = date(2026, 11, 2)
        for text, start, end in (
                ("Saturday, November 28, 2026, from 2:00 p.m. to 5:00 p.m. local time",
                 "11-28 14:00", "11-28 17:00"),
                ("Saturday, December 12, and Sunday, December 13, 2026, from 2:00 p.m. to "
                 "5:00 p.m. local time.", "12-12 14:00", "12-13 17:00"),
                ("September 8 at 10:00 a.m. to December 1, 2026, at 10:00 a.m. local time",
                 "09-08 10:00", "12-01 10:00"),
                ("Tuesday, December 15, at 10:00 a.m. to Monday, December 21, at 8:00 p.m. "
                 "local time", "12-15 10:00", "12-21 20:00"),
                ("From Tuesday, December 1, at 12:00 a.m. to Tuesday, January 5, 2027, at "
                 "12:00 p.m. local time", "12-01 00:00", "01-05 12:00")):
            span = officialpage.read_window(text, published)
            self.assertIsNotNone(span, text)
            self.assertEqual((start, end), tuple(f"{d:%m-%d %H:%M}" for d in span), text)
        year_turn = officialpage.read_window(
            "December 29 at 10:00 a.m. to January 3, 2027, at 8:00 p.m. local time", published)
        self.assertEqual(2026, year_turn[0].year)

    def test_doubtful_dates_are_refused(self):
        for text in (
                "Monday, November 28, 2026, from 2:00 p.m. to 5:00 p.m. local time",  # a Saturday
                "November 30, 2026, from 5:00 p.m. to 2:00 p.m. local time",
                "February 30, 2026, from 2:00 p.m. to 5:00 p.m. local time",
                "Friday, November 27, at 5:00 p.m. PST to Saturday, November 28, 2026, at "
                "8:00 p.m. PST.",
                "Orionids October 19 at 5:00 p.m. to October 24 11:59 p.m. local time"):
            self.assertIsNone(officialpage.read_window(text, date(2026, 11, 2)), text)
        self.assertEqual({"window": None, "raids": []},
                         officialpage.parse("<p>Hello</p>", date(2026, 11, 2)))


class LeekPage(unittest.TestCase):
    def test_single_range_and_zoned_times(self):
        single = leekpage.parse(leek_page(
            "Raid&nbsp;Day", "raid-day",
            'data-kind="single" data-start="2026-11-28T14:00:00" data-end="2026-11-28T17:00:00"'))
        self.assertEqual({"title": "Raid Day", "type": "raid-day", "start": "2026-11-28T14:00",
                          "end": "2026-11-28T17:00",
                          "spans": [("2026-11-28T14:00", "2026-11-28T17:00")]}, single)
        zoned = leekpage.parse(leek_page(
            "League", "go-battle-league",
            'data-kind="start" data-start="2026-12-01T13:00:00-08:00"',
            'data-kind="end" data-start="2026-12-08T13:00:00-08:00"'))
        self.assertEqual(("2026-12-01T21:00Z", "2026-12-08T21:00Z"),
                         (zoned["start"], zoned["end"]))
        self.assertIsNone(leekpage.parse("<h1 class=\"page-title\">X</h1>")["start"])

    def test_separate_days_and_accented_kinds(self):
        def day(text):
            return f'data-kind="day" data-start="{text}T10:00:00" data-end="{text}T18:00:00"'

        url = LEEK + "fest/"
        page = leekpage.parse(leek_page("Fest", "pok\u00e9mon-go-fest", day("2026-11-14"),
                                        day("2026-11-15"), day("2026-11-21")))
        self.assertEqual("pokemon-go-fest", page["type"])
        found = backfill.entries(url, page, date(2026, 6, 1), "2026-11-30T00:00:00Z")
        self.assertEqual([("fest", "2026-11-14T10:00", "2026-11-15T18:00"),
                          ("fest#2", "2026-11-21T10:00", "2026-11-21T18:00")],
                         [(e["id"], e["start"], e["end"]) for e in found])


class CalendarChecks(unittest.TestCase):
    def test_official_bosses_and_the_contradicted_entry(self):
        items = [feed(*METAGROSS), post("twilight")]
        shown = schedule.apply(items, pages())
        metagross = next(i for i in shown if i["title"].startswith("Mega Metagross"))
        [note] = metagross["notes"]
        self.assertEqual("conflict", note["kind"])
        self.assertIn("Mega Beedrill, Mega Houndoom, Mega Sableye and Mega Manectric",
                      note["text"])
        self.assertEqual(NEWS + "twilight", note["links"][0]["url"])
        [added] = [i for i in shown if i.get("derived")]
        self.assertEqual("Mega Beedrill, Mega Houndoom, Mega Sableye and Mega Manectric "
                         "in Mega Raids", added["title"])
        self.assertEqual(("2026-11-24T10:00", "2026-11-30T20:00"),
                         (added["event"]["start"], added["event"]["end"]))
        self.assertEqual("", added["first_seen"])
        self.assertNotIn("notes", items[0], "the saved list is not changed")

        grouped = events.build(shown)
        anchor = next(a for a in grouped["events"] if a["id"] == added["id"])
        self.assertEqual(("raids", [items[1]["id"]]), (anchor["group"], anchor["official"]))

    def test_no_second_entry_or_conflict_when_the_feed_agrees(self):
        agreeing = feed("four", "Mega Beedrill, Mega Houndoom and more in Mega Raids",
                        "raid-battles", "2026-11-24T10:00:00.000", "2026-11-30T20:00:00.000",
                        "Bosses: Mega Beedrill, Mega Houndoom, Mega Sableye, Mega Manectric")
        before = feed("last-week", "Mega Banette in Mega Raids", "raid-battles",
                      "2026-11-18T06:00:00.000", "2026-11-25T06:00:00.000")
        five = feed("deoxys", "Deoxys in 5-star Raid Battles", "raid-battles",
                    "2026-11-25T06:00:00.000", "2026-12-01T22:00:00.000", "Bosses: Deoxys")
        shown = schedule.apply([agreeing, before, five], pages())
        self.assertEqual([], [i for i in shown if i.get("derived") or i.get("notes")])

    def test_short_events_and_footnoted_tiers_change_nothing(self):
        short = TWILIGHT.replace(WINDOW, "<p>Saturday, November 28, 2026, from 2:00 p.m. to "
                                         "5:00 p.m. local time</p>")
        shown = schedule.apply([feed(*METAGROSS)], pages(html=short))
        self.assertEqual(1, len(shown))
        self.assertNotIn("notes", shown[0])

    def test_a_page_opening_with_another_events_dates_adds_no_raids(self):
        found = pages(NEWS + "go-fest-final-details")
        shown = schedule.apply([feed(*METAGROSS)], found)
        self.assertEqual(1, len(shown))
        self.assertNotIn("notes", shown[0])

    def test_correction_applies_only_while_the_feed_says_the_same(self):
        corrections = [{
            "url": LEEK + "metagross/", "was_start": "2026-11-25T06:00",
            "start": "2026-11-30T20:00", "note": "Reported later.",
            "sources": [{"name": "Site", "url": "https://www.theclick.gg/x/"}]}]
        [fixed] = schedule.apply([feed(*METAGROSS)], corrections=corrections)
        self.assertEqual("2026-11-30T20:00", fixed["event"]["start"])
        self.assertEqual("reported", fixed["notes"][0]["kind"])
        self.assertIn("25 Nov 06:00", fixed["notes"][0]["text"])
        moved = feed("metagross", METAGROSS[1], "raid-battles", "2026-11-30T20:00:00.000",
                     "2026-12-01T22:00:00.000")
        [kept] = schedule.apply([moved], corrections=corrections)
        self.assertNotIn("notes", kept)

    def test_undated_entries_take_their_page_dates(self):
        undated = feed("clefable", "Clefable Super Mega Raid Day", "raid-day", None, None)
        found = {"official": {}, "leekduck": {undated["url"]: {
            "start": "2026-11-28T14:00", "end": "2026-11-28T17:00"}}}
        [filled] = schedule.apply([undated], found)
        self.assertEqual("2026-11-28T14:00", filled["event"]["start"])
        self.assertEqual("dates", filled["notes"][0]["kind"])
        page = block("Clefable Super Mega Raid Day", "<p>Saturday, November 28, 2026, from "
                     "2:00 p.m. to 5:00 p.m. local time</p>")
        [filled] = schedule.apply([undated], pages(NEWS + "clefable", page))
        self.assertEqual("2026-11-28T17:00", filled["event"]["end"])
        [still] = schedule.apply([undated])
        self.assertIsNone(still["event"]["start"])

    def test_official_dates_win_over_the_feed(self):
        wrong = feed("tw", "Twilight Wishes", "event", "2026-11-24T10:00:00.000",
                     "2026-12-01T20:00:00.000")
        last_year = feed("old", "Twilight Wishes", "event", "2025-11-24T10:00:00.000",
                         "2025-11-30T20:00:00.000")
        shown = schedule.apply([wrong, last_year], pages())
        fixed = next(i for i in shown if i["id"] == wrong["id"])
        self.assertEqual("2026-11-30T20:00", fixed["event"]["end"])
        self.assertIn("1 Dec 20:00", fixed["notes"][0]["text"])
        other = next(i for i in shown if i["id"] == last_year["id"])
        self.assertNotIn("notes", other)

    def test_a_known_date_survives_a_feed_that_loses_it(self):
        store = {"items": [], "updated": None}
        dated = feed("x", "Raid Day", "raid-day", "2026-12-19T14:00", "2026-12-19T17:00")
        storage.merge(store, [dated], NOW)
        storage.merge(store, [feed("x", "Raid Day", "raid-day", None, None)], NOW)
        self.assertEqual("2026-12-19T14:00", store["items"][0]["event"]["start"])
        storage.merge(store, [feed("x", "Raid Day", "raid-day", "2026-12-20T14:00",
                                   "2026-12-20T17:00")], NOW)
        self.assertEqual("2026-12-20T14:00", store["items"][0]["event"]["start"])


class EventPagesSource(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def fetch(self, store, answers, now=NOW):
        fetcher = samples.FakeFetcher(answers)
        result = eventpages.fetch(Context(fetcher, now, self.data, {}, store=store))
        result.save()
        return fetcher, result

    def test_reads_new_posts_and_undated_entries_then_rests(self):
        undated = feed("clefable", "Clefable Day", "raid-day", None, None)
        store = {"items": [undated, post("twilight"),
                           post("ancient", when="2026-01-01T12:00:00Z")]}
        answers = {undated["url"]: leek_page(
            "Clefable Day", "raid-day",
            'data-kind="single" data-start="2026-11-28T14:00:00" data-end="2026-11-28T17:00:00"'
        ), NEWS + "twilight": TWILIGHT}
        _, result = self.fetch(store, answers)
        self.assertEqual([], result.items)
        saved = eventpages.load(self.data / eventpages.FILE)
        self.assertEqual([NEWS + "twilight"], list(saved["official"]))
        self.assertEqual("2026-11-28T14:00", saved["leekduck"][undated["url"]]["start"])
        again = eventpages._wanted(store, saved, NOW + timedelta(hours=1))
        self.assertEqual([], again)
        later = eventpages._wanted(store, saved, NOW + timedelta(hours=12))
        self.assertEqual([NEWS + "twilight"], [url for _, url, _ in later],
                         "an event that is still on is read again")

    def test_one_missing_page_is_not_a_failure_but_all_of_them_is(self):
        store = {"items": [post("twilight"), post("gone")]}
        self.fetch(store, {NEWS + "twilight": TWILIGHT})
        self.assertEqual(1, len(eventpages.load(self.data / eventpages.FILE)["official"]))
        with self.assertRaises(Exception):
            self.fetch({"items": [post("gone")]}, {}, NOW + timedelta(days=1))


class Backfill(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_names_dated_before_the_start_are_skipped(self):
        sitemap = "".join(f"<loc>{u}</loc>" for u in (
            LEEK + "mega-x-in-mega-raids-may-2026/", LEEK + "mega-y-in-mega-raids-june-2026/",
            LEEK + "community-day-2025/", LEEK + "twilight/", "https://leekduck.com/eggs/",
            "https://evil.test/events/a/"))
        self.assertEqual([LEEK + "mega-y-in-mega-raids-june-2026/", LEEK + "twilight/"],
                         backfill.candidate_pages(sitemap, date(2026, 6, 1)))

    def test_collects_finished_events_and_official_pages(self):
        def single(day):
            return (f'data-kind="single" data-start="{day}T14:00:00" '
                    f'data-end="{day}T17:00:00"')

        answers = {
            backfill.SITEMAP: f"<loc>{LEEK}done/</loc><loc>{LEEK}future/</loc>",
            LEEK + "done/": leek_page("Done", "raid-day", single("2026-09-12")),
            LEEK + "future/": leek_page("Future", "raid-day", single("2027-01-09")),
            backfill.NEWS.format(0): (
                samples.card("twilight", "Twilight", samples.ms(2026, 11, 2))
                + samples.card("old", "Old", samples.ms(2026, 1, 2))),
            NEWS + "twilight": TWILIGHT,
        }
        content = backfill.collect(samples.FakeFetcher(answers),
                                   datetime(2026, 12, 1, tzinfo=timezone.utc),
                                   date(2026, 9, 1), report=lambda text: None)
        self.assertEqual(["done"], [e["id"] for e in content["events"]])
        self.assertEqual([NEWS + "twilight"], [p["url"] for p in content["posts"]])
        (self.folder / schedule.PAST_FILE).write_text(backfill.dump(content), encoding="utf-8")
        past = schedule.load_past(self.folder)
        self.assertEqual(2, len(past["items"]))
        self.assertTrue(all(i["past"] and i["first_seen"] == "" for i in past["items"]))


class OnThePage(unittest.TestCase):
    def test_past_events_are_shown_but_never_new_alerted_or_saved(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "site").mkdir()
        (root / "data").mkdir()
        (root / "config.json").write_text(
            json.dumps({"sources": {"official": {"enabled": True}}}), encoding="utf-8")
        content = {"since": "2026-06-01", "checked": "2026-11-30", "pages": {}, "posts": [],
                   "events": [{"id": "done", "title": "A Finished Day", "type": "raid-day",
                               "start": "2026-09-12T14:00", "end": "2026-09-12T17:00",
                               "url": LEEK + "done/"}]}
        (root / "data" / schedule.PAST_FILE).write_text(backfill.dump(content), encoding="utf-8")
        sent = []
        from tracker import alerts
        original = alerts.send
        alerts.send = lambda items, env: sent.extend(items)
        self.addCleanup(setattr, alerts, "send", original)
        fetcher = samples.FakeFetcher({official.URL: samples.OFFICIAL_PAGE})
        for _ in range(2):
            with redirect_stdout(StringIO()):
                run.run(root, {}, fetcher=fetcher, now=samples.NOW)
        data = json.loads((root / "dist" / "data.json").read_text(encoding="utf-8"))
        [past] = [i for i in data["items"] if i["title"] == "A Finished Day"]
        self.assertEqual("", past["first_seen"])
        self.assertEqual("2026-06-01", data["calendarSince"])
        self.assertIn("A Finished Day", [e["title"] for e in data["events"]])
        self.assertNotIn("A Finished Day",
                         (root / "data" / "items.json").read_text(encoding="utf-8"))
        self.assertEqual([], sent)

    def test_the_committed_files_meet_the_rules(self):
        past = schedule.load_past(ROOT / "data")
        self.assertGreater(len(past["items"]), 100)
        self.assertEqual("2026-06-01", past["since"])
        self.assertTrue(schedule.load_corrections(ROOT / "data"))


if __name__ == "__main__":
    unittest.main()
