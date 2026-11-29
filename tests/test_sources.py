import unittest
from datetime import timedelta
from pathlib import Path

from tracker import feeds, model
from tracker.sources import Context, SourceError, gohub, official, reddit, scrapedduck

from . import samples


class OfficialNews(unittest.TestCase):
    def test_reads_cards(self):
        items = official.parse(samples.OFFICIAL_PAGE)
        self.assertEqual(3, len(items))
        first = items[0]
        self.assertEqual("https://pokemongo.com/news/tropical-paradise-2026", first["url"])
        self.assertEqual("Make a splash during the Tropical Paradise event in Pokémon GO!",
                         first["title"])
        self.assertEqual("2026-11-25T12:00:00Z", first["published"])
        self.assertEqual((model.OFFICIAL, model.EVENTS), (first["label"], first["topic"]))

    def test_markup_inside_title_and_teaser_label(self):
        items = official.parse(samples.OFFICIAL_PAGE)
        self.assertEqual(model.TEASE, items[1]["label"])
        self.assertEqual("Dance under the moonlight during Clefable Super Mega Raid Day!",
                         items[2]["title"])
        self.assertEqual(model.RAIDS, items[2]["topic"])

    def test_changed_layout_is_reported(self):
        with self.assertRaises(SourceError):
            official.parse("<html><body><p>Redesigned</p></body></html>")


class Calendar(unittest.TestCase):
    def test_events_keep_their_times_and_details(self):
        items = scrapedduck.parse(samples.EVENTS_JSON)
        lugia = items[1]
        self.assertEqual(model.RAIDS, lugia["topic"])
        self.assertEqual(model.OFFICIAL, lugia["label"])
        self.assertIsNone(lugia["published"])
        self.assertEqual("2026-11-24T10:00:00.000", lugia["event"]["start"])
        self.assertIn("Bosses: Lugia", lugia["summary"])
        self.assertIsNone(items[2]["event"]["start"])

    def test_one_bad_entry_is_skipped(self):
        broken = samples.EVENTS_JSON[:-1] + ', {"name": "no id"}]'
        self.assertEqual(3, len(scrapedduck.parse(broken)))

    def test_format_changes_are_reported(self):
        for text in ("<html>", '{"events": []}', "[]", '[{"id": 1}, {"id": 2}]'):
            with self.assertRaises(SourceError, msg=text):
                scrapedduck.parse(text)

    def test_unsafe_scheme_is_dropped(self):
        bad = samples.EVENTS_JSON.replace(
            "https://leekduck.com/events/lugia-raids/", "javascript:alert(1)")
        self.assertEqual(2, len(scrapedduck.parse(bad)))


class Feeds(unittest.TestCase):
    def test_doctype_is_refused(self):
        with self.assertRaises(SourceError):
            feeds.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')

    def test_gohub_skips_other_games_and_trailers(self):
        items = gohub.parse(samples.GOHUB_MAIN)
        self.assertEqual(["Tropical Paradise Brings Pyukumuku to Pokémon GO"],
                         [i["title"] for i in items])
        self.assertEqual("Pyukumuku makes its debut …", items[0]["summary"])
        self.assertEqual(model.GUIDE, items[0]["label"])
        self.assertEqual("2026-11-25T17:54:53Z", items[0]["published"])

    def test_gohub_summary_keeps_styled_words(self):
        entry = {
            "summary": "<p>It is a and type boss [&#8230;]</p>",
            "content": '<p></p><p><strong>Clefable </strong>is a <span class="type">Fairy</span> '
                       'and <span class="type">Flying</span> type Super Mega Raid boss.</p>',
        }
        self.assertEqual("Clefable is a Fairy and Flying type Super Mega Raid boss.",
                         gohub._summary(entry))

    def test_gohub_fetch_merges_feeds_and_drops_old_posts(self):
        fetcher = samples.FakeFetcher({gohub.FEEDS[0]: samples.GOHUB_MAIN,
                                       gohub.FEEDS[1]: samples.GOHUB_DATAMINE})
        result = gohub.fetch(Context(fetcher, samples.NOW, Path("."), {}))
        self.assertEqual(2, len(result.items))
        self.assertEqual(model.DATAMINE, result.items[1]["label"])

    def test_gohub_survives_one_dead_feed_but_not_two(self):
        context = Context(samples.FakeFetcher({gohub.FEEDS[0]: samples.GOHUB_MAIN}),
                          samples.NOW, Path("."), {})
        self.assertEqual(1, len(gohub.fetch(context).items))
        context.fetcher = samples.FakeFetcher({})
        with self.assertRaises(SourceError):
            gohub.fetch(context)

    def test_reddit_atom(self):
        [item] = reddit.parse(samples.REDDIT)
        self.assertEqual(model.LEAK, item["label"])
        self.assertEqual("Details here", item["summary"])
        self.assertEqual("2026-11-28T10:00:00Z", item["published"])


class Model(unittest.TestCase):
    def test_exactly_one_known_label(self):
        with self.assertRaises(ValueError):
            model.make_item("x", "k", "t", "https://e.test/", "Gossip", model.EVENTS)

    def test_long_summaries_are_cut_at_a_word(self):
        item = model.make_item("x", "k", "t", "https://e.test/", model.RUMOR, model.EVENTS,
                               published=samples.NOW - timedelta(days=1), summary="word " * 200)
        self.assertLessEqual(len(item["summary"]), model.SUMMARY_LIMIT)
        self.assertTrue(item["summary"].endswith("word…"))

    def test_id_is_stable(self):
        make = lambda title: model.make_item(
            "x", "k", title, "https://e.test/", model.RUMOR, model.EVENTS)
        self.assertEqual(make("a")["id"], make("b")["id"])


if __name__ == "__main__":
    unittest.main()
