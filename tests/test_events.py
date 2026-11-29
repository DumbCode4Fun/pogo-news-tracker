"""Labels (guide, rumor, leak) and which announced event an article is about."""

import json
import tempfile
import unittest
from pathlib import Path

from tracker import build, events, record, storage, tagging
from tracker import model as m

HOME = {"official": "https://pokemongo.com/news/", "scrapedduck": "https://leekduck.com/",
        "gohub": "https://pokemongohub.net/", "youtube": "https://www.youtube.com/watch?v="}


def make(source, title, date="2026-11-25T12:00:00Z", label=None, event=None, slug=None,
         summary=""):
    if label is None:
        label = tagging.community_label(title) if source == "gohub" else m.OFFICIAL
    slug = slug or "".join(c for c in title.lower() if c.isascii() and c.isalnum())[:40]
    made = m.make_item(source, f"{title}|{date}", title, HOME[source] + slug, label, m.EVENTS,
                       event=event, summary=summary)
    return dict(made, date=date, first_seen=date)


def entry(title, kind, start, end=None):
    return make("scrapedduck", title, "2026-11-29T19:00:00Z",
                event={"start": start, "end": end or start, "type": kind})


CLEFABLE = entry("Clefable Super Mega Raid Day", "raid-day", None)
INTELEON = entry("Gigantamax Inteleon Max Battle Day", "max-battles", "2026-12-05T14:00:00.000")
PARADISE = entry("Tropical Paradise", "event", "2026-12-01T10:00:00.000",
                 "2026-12-07T20:00:00.000")
SLOWBRO = entry("Mega Slowbro in Mega Raids", "raid-battles", "2026-12-02T06:00:00.000",
                "2026-12-08T22:00:00.000")
LUGIA = entry("Lugia in 5-star Raid Battles", "raid-battles", "2026-12-23T06:00:00.000",
              "2026-12-29T22:00:00.000")
LUGIA_HOUR = entry("Lugia Raid Hour", "raid-hour", "2026-12-23T18:00:00.000")
COMMUNITY = entry("December Community Day 2026", "community-day", "2026-12-12T14:00:00.000")
PASS = entry("GO Pass: December", "go-pass", "2026-12-01T10:00:00.000",
             "2027-01-05T10:00:00.000")
CALENDAR = [CLEFABLE, INTELEON, PARADISE, SLOWBRO, LUGIA, LUGIA_HOUR, COMMUNITY, PASS]


def grouped(*news):
    result = events.build([*CALENDAR, *news])
    titles = {a["id"]: a["title"] for a in result["events"] + result["stories"]}
    about = {i["title"]: titles.get(result["about"].get(i["id"])) for i in news}
    covers = {i["title"]: {titles[x] for x in result["covers"].get(i["id"], [])} for i in news}
    return about, covers


class UsersExamples(unittest.TestCase):
    """The three complaints: confirmed things shown as rumors."""

    def test_clefable_super_mega_raid_day_guides(self):
        titles = ["Super Mega Clefable Raid Day", "Super Mega Clefable Raid Guide",
                  "Is Mega Clefable any good for Pokémon GO Raids?"]
        news = [make("gohub", t, "2026-11-28T05:00:00Z") for t in titles]
        about, _ = grouped(*news)
        for item in news:
            self.assertEqual(m.GUIDE, item["label"], item["title"])
            self.assertEqual("Clefable Super Mega Raid Day", about[item["title"]])

    def test_gigantamax_inteleon(self):
        item = make("gohub", "Gigantamax Inteleon Max Battle Day: Shiny Debut & Bonuses")
        self.assertEqual(m.GUIDE, item["label"])
        self.assertEqual("Gigantamax Inteleon Max Battle Day", grouped(item)[0][item["title"]])

    def test_pyukumuku_tropical_paradise_and_the_weekly_roundup(self):
        article = make("gohub",
                       "Tropical Paradise Brings Pyukumuku and Super Max Mega Slowbro to Pokémon GO")
        weekly = make("gohub", "This Week in Pokémon GO: Pyukumuku and Shiny Gigantamax Inteleon "
                      "Debut", summary="Tropical Paradise opens on Tuesday.")
        about, covers = grouped(article, weekly)
        self.assertEqual([m.GUIDE, m.GUIDE], [article["label"], weekly["label"]])
        self.assertEqual("Tropical Paradise", about[article["title"]],
                         "the longer name wins over Mega Slowbro")
        self.assertIsNone(about[weekly["title"]], "a roundup belongs to no single event")
        self.assertEqual({"Tropical Paradise", "Gigantamax Inteleon Max Battle Day"},
                         covers[weekly["title"]])


class CounterCases(unittest.TestCase):
    def test_claims_about_announced_pokemon_stay_unconfirmed(self):
        cases = {
            "Rumor: Mega Clefable Super Mega Raid Day could get a Shiny": m.RUMOR,
            "Leaked: Gigantamax Inteleon Max Battle Day bonuses": m.LEAK,
            "Datamine hints at a Tropical Paradise raid change": m.DATAMINE,
            "Speculation: is Mega Slowbro coming back to raids?": m.RUMOR,
            "Tropical Paradise might bring a new Pyukumuku costume": m.RUMOR,
        }
        news = [make("gohub", title) for title in cases]
        about, covers = grouped(*news)
        for item in news:
            self.assertEqual(cases[item["title"]], item["label"], item["title"])
            self.assertIsNone(about[item["title"]], item["title"])
            self.assertEqual(set(), covers[item["title"]], item["title"])

    def test_rumor_is_never_the_default(self):
        for title in ("A (Spending) Guide For Eternatus", "ANA Launches Blue Pokémon Jet",
                      "A PvP Analysis on the Move Rebalance", "Noibat Spotlight Hour guide",
                      "May 2027 Community Day: what to know", "You may want to save Stardust"):
            self.assertEqual(m.GUIDE, tagging.community_label(title), title)

    def test_tags_can_mark_a_claim(self):
        self.assertEqual(m.RUMOR, tagging.community_label("Bottle caps?", ["Speculation"]))
        self.assertEqual(m.LEAK, tagging.community_label("New forms", ["leak", "news"]))

    def test_unmatched_guides_are_not_called_confirmed(self):
        item = make("gohub", "A (Spending) Guide For Eternatus")
        about, covers = grouped(item)
        self.assertIsNone(about[item["title"]])
        self.assertEqual(set(), covers[item["title"]])

    def test_one_shared_name_is_not_enough(self):
        about, _ = grouped(make("gohub", "Clefable evolution line explained"),
                           make("gohub", "Lugia in the PvP meta"))
        self.assertEqual([None, None], list(about.values()))

    def test_month_alone_does_not_pick_an_event(self):
        about, covers = grouped(make("gohub", "Best Stardust ideas for December"),
                                make("gohub", "Pokémon GO December 2026 Events roundup"))
        self.assertEqual([None, None], list(about.values()))
        self.assertEqual([set(), set()], list(covers.values()))
        about, _ = grouped(make("gohub", "December 2026 Community Day guide"),
                           make("gohub", "December 2026 GO Pass rewards"))
        self.assertEqual(["December Community Day 2026", "GO Pass: December"],
                         list(about.values()))

    def test_raid_hour_needs_its_word(self):
        about, _ = grouped(make("gohub", "Lugia raid guide", "2026-12-20T00:00:00Z"),
                           make("gohub", "Lugia Raid Hour tips", "2026-12-20T00:00:00Z"))
        self.assertEqual(["Lugia in 5-star Raid Battles", "Lugia Raid Hour"], list(about.values()))

    def test_old_news_does_not_attach_to_a_later_event(self):
        about, _ = grouped(make("gohub", "Lugia raid guide", "2026-08-01T00:00:00Z"))
        self.assertEqual([None], list(about.values()))


class Stories(unittest.TestCase):
    def test_official_post_without_a_calendar_entry_gathers_its_guides(self):
        post = make("official", "November 2026 Community Day: Pawniard", "2026-10-21T00:00:00Z")
        guide = make("gohub", "Pawniard Community Day (November 2026)", "2026-11-21T00:00:00Z")
        video = make("youtube", "Pawniard will be featured during November Community Day!",
                     "2026-11-21T00:00:00Z")
        old_guide = make("gohub", "Pawniard Community Day (November 2025)", "2025-11-01T00:00:00Z")
        result = events.build([post, guide, video, old_guide])
        [story] = result["stories"]
        self.assertEqual((story["official"], story["guides"], story["videos"]),
                         ([post["id"]], [guide["id"]], [video["id"]]))

    def test_words_shared_by_many_posts_do_not_pick_one(self):
        posts = [make("official", f"Get ready for Wild Area part {n}", key) for n, key in
                 enumerate(["2026-11-01T00:00:00Z"] * 5)]
        video = make("youtube", "The Wild Area countdown", "2026-11-02T00:00:00Z")
        self.assertEqual([], events.build([*posts, video])["stories"])

    def test_notices_do_not_gather_news(self):
        notice = make("official", "Notice Regarding Gameplay in Osaka Wild Area",
                      "2026-11-11T00:00:00Z")
        video = make("youtube", "Osaka Wild Area highlights", "2026-11-12T00:00:00Z")
        self.assertEqual([], events.build([notice, video])["stories"])


class Relabel(unittest.TestCase):
    def test_saved_items_get_todays_labels(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "items.json"
        saved = [dict(make("gohub", title, label=m.GUIDE), label="Rumor / analysis") for title in
                 ("Super Mega Clefable Raid Guide", "Are Bottlecaps coming? Speculation")]
        saved.append(make("official", "News"))
        path.write_text(json.dumps({"version": 1, "items": saved}), encoding="utf-8")
        labels = [i["label"] for i in storage.load_items(path)["items"]]
        self.assertEqual([m.GUIDE, m.RUMOR, m.OFFICIAL], labels)
        self.assertEqual([m.OFFICIAL, m.TEASE, m.DATAMINE, m.LEAK, m.RUMOR, m.GUIDE], m.LABELS)

    def test_guides_are_not_counted_as_claims(self):
        items = [make("gohub", "A guide"), make("gohub", "A rumor", label=m.RUMOR)]
        self.assertEqual([m.RUMOR], [r["label"] for r in record.track_record(items, [])])


class PageData(unittest.TestCase):
    def test_build_carries_events_and_versions_the_scripts(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "site").mkdir()
        (root / "site" / "index.html").write_text(
            '<link href="style.css"><script src="app.js"></script>'
            '<a href="https://example.test/other.js">x</a>', encoding="utf-8")
        (root / "site" / "app.js").write_text('import "./ui.js";\nfetch("data.json");',
                                              encoding="utf-8")
        (root / "site" / "ui.js").write_text("export {};", encoding="utf-8")
        (root / "site" / "style.css").write_text("a{}", encoding="utf-8")
        guide = make("gohub", "Super Mega Clefable Raid Guide", "2026-11-28T00:00:00Z")
        data = build.build(root, {"updated": None, "items": [CLEFABLE, guide]}, {},
                           {"sources": {}})
        page = (root / "dist" / "index.html").read_text(encoding="utf-8")
        script = (root / "dist" / "app.js").read_text(encoding="utf-8")
        version = page.split("app.js?v=")[1][:10]
        self.assertIn(f'style.css?v={version}', page)
        self.assertIn(f'"./ui.js?v={version}"', script)
        self.assertIn('fetch("data.json")', script)
        self.assertIn('"https://example.test/other.js"', page)
        [event] = data["events"]
        self.assertEqual([guide["id"]], event["guides"])
        self.assertEqual(CLEFABLE["id"], next(
            i for i in data["items"] if i["id"] == guide["id"])["about"])
        self.assertEqual("raids", event["group"])


if __name__ == "__main__":
    unittest.main()
