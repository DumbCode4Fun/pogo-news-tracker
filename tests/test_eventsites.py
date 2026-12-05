"""Announcements on official event pages."""

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from tracker import events
from tracker import model as m
from tracker.sources import Context, SourceError, eventsites

from . import samples

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
HUB = "https://pokemongo.com/en/gotour"
GLOBAL = "https://pokemongo.com/gotour/global"
NEWS_PAGE = (
    '<nav><a href="/en/events">Events</a><a href="/en/gotour">GO Tour</a>'
    '<a href="/en/store">Store</a><a href="/en/code-redemption">Code</a></nav>')


def heading(level, text):
    return f'<div class="_textBlock_1 size:heading-{level} _size:heading-{level}_1">{text}</div>'


def event_page(title, *blocks, links=""):
    body = "".join(blocks)
    return (f"<html><head><title>{title} — Pokémon GO</title></head><body>{links}"
            '<nav><input data-target="#whats-new"/><input data-target="#featured-pokemon"/>'
            '</nav><div id="whats-new"><div class="a size:heading-1">What\'s New</div>'
            f'{body}</div><div id="featured-pokemon"><div class="x size:heading-2">'
            "Raid bosses</div><p>Not an announcement.</p></div></body></html>")


LINKS = ('<a href="/gotour/losangeles">LA</a><a href="/gotour/global">Global</a>'
         '<a href="/gotour/losangeles/tickets">Tickets</a><a href="https://evil.test/gotour/x">x</a>')
TOUR = event_page(
    "Pokémon GO Tour: Alola – Global",
    heading(2, "Meet Type: Null and Silvally!"),
    "<p>Type: Null* and Silvally**, the Synthetic Pokémon, will debut in raids.</p>",
    "<p>*If you&#x27;re lucky.</p>",
    heading(3, "Shiny Poipole makes its debut!"),
    '<div class="_t size:body _size:body_1">Trainers can meet Shiny Poipole.</div>',
    links=LINKS)


class Reading(unittest.TestCase):
    def test_announcements_stay_inside_the_whats_new_block(self):
        page = eventsites.parse(TOUR)
        self.assertEqual("Pokémon GO Tour: Alola – Global", page["title"])
        self.assertEqual([
            ("Meet Type: Null and Silvally!",
             "Type: Null* and Silvally**, the Synthetic Pokémon, will debut in raids."),
            ("Shiny Poipole makes its debut!", "Trainers can meet Shiny Poipole."),
        ], page["announcements"])

    def test_pages_are_found_from_the_news_header(self):
        self.assertEqual([HUB], eventsites.discover(NEWS_PAGE))
        self.assertEqual([], eventsites.discover('<a href="/en/store">Shop</a>'))
        self.assertEqual(
            ["https://pokemongo.com/gotour/losangeles", GLOBAL],
            eventsites._subpages(HUB, eventsites.parse(TOUR)["links"]))

    def test_a_page_without_the_block_has_no_announcements(self):
        self.assertEqual([], eventsites.parse("<html><title>X</title><p>Hi</p></html>")["announcements"])


class Source(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.answers = {eventsites.NEWS: NEWS_PAGE,
                        HUB: event_page("Pokémon GO Tour: Alola", links=LINKS),
                        GLOBAL: TOUR,
                        "https://pokemongo.com/gotour/losangeles": event_page("LA")}

    def run_once(self, answers=None):
        context = Context(samples.FakeFetcher(answers or self.answers), NOW, self.data, {},
                          store={"items": []})
        result = eventsites.fetch(context)
        result.save()
        return result.items

    def test_lists_what_is_there_then_only_what_is_new(self):
        first = self.run_once()
        self.assertEqual(
            ["Pokémon GO Tour: Alola – Global: Meet Type: Null and Silvally!",
             "Pokémon GO Tour: Alola – Global: Shiny Poipole makes its debut!"],
            [i["title"] for i in first])
        self.assertTrue(all(i["label"] == m.OFFICIAL and i["url"] == GLOBAL for i in first))
        self.assertEqual([], self.run_once())

        self.answers[GLOBAL] = event_page(
            "Pokémon GO Tour: Alola – Global", heading(2, "A new surprise!"),
            "<p>Something else.</p>")
        [new] = self.run_once()
        self.assertEqual("Pokémon GO Tour: Alola – Global: A new surprise!", new["title"])
        saved = json.loads((self.data / eventsites.STATE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(["A new surprise!"], saved[GLOBAL])

    def test_a_layout_change_is_reported(self):
        with self.assertRaises(SourceError):
            self.run_once({eventsites.NEWS: "<html><a href=\"/en/store\">x</a></html>"})

    def test_the_item_attaches_to_the_calendar_entry_of_the_event(self):
        [first, *_] = self.run_once()
        calendar = m.make_item(
            "scrapedduck", "tour", "Pokémon GO Tour: Alola - Global 2027",
            "https://leekduck.com/events/pokemon-go-tour-alola-global-2027/", m.OFFICIAL,
            m.EVENTS, event={"start": "2027-02-27T10:00:00.000", "end": "2027-02-28T18:00:00.000",
                             "type": "pokemon-go-tour"})
        calendar.update(date="2026-11-29T12:00:00Z", first_seen="2026-11-29T12:00:00Z")
        first.update(date="2026-12-05T12:00:00Z", first_seen="2026-12-05T12:00:00Z")
        grouped = events.build([calendar, first])
        self.assertEqual({first["id"]: calendar["id"]}, grouped["about"])


if __name__ == "__main__":
    unittest.main()
