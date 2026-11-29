"""Videos uploaded twice, video-only chains and "eyes" teasers."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO
from pathlib import Path

from tracker import alerts, chains, run, storage, tagging
from tracker import model as m
from tracker.duplicates import fold
from tracker.sources import youtube

from .samples import NOW, FakeFetcher


def video(ident, title, published="2026-11-24T00:00:08Z", description="Intro"):
    made = m.make_item("youtube", ident, title, youtube.VIDEO + ident,
                       tagging.official_label(title), m.EVENTS,
                       published=m.parse_iso_utc(published), summary=description)
    return made


def other(source, title, date="2026-11-24T10:00:00Z"):
    home = {"official": "https://pokemongo.com/news/x", "gohub": "https://pokemongohub.net/x"}
    made = m.make_item(source, title, title, home[source], m.OFFICIAL, m.EVENTS)
    return dict(made, date=date, first_seen=date)


def links(item):
    return sorted([item["url"], *(extra["url"] for extra in item.get("also", []))])


TWICE = [video("aaaaaaaaaaa", "A new Season is coming!", "2026-11-23T14:00:10Z"),
         video("bbbbbbbbbbb", "A new  season is coming!", "2026-11-23T14:00:32Z")]


class Duplicates(unittest.TestCase):
    def test_same_title_same_day_becomes_one_entry_with_both_links(self):
        store = {"items": []}
        added = storage.merge(store, TWICE, NOW)
        [kept] = store["items"]
        self.assertEqual([kept["id"]], [i["id"] for i in added], "one piece of news, not two")
        self.assertEqual(sorted(i["url"] for i in TWICE), links(kept))
        self.assertEqual("2026-11-23T14:00:10Z", kept["published"])

    def test_later_runs_neither_add_it_again_nor_call_it_new(self):
        store = {"items": []}
        storage.merge(store, TWICE, NOW)
        first = json.dumps(store["items"], sort_keys=True)
        for hours in (12, 24):
            self.assertEqual([], storage.merge(store, TWICE, NOW + timedelta(hours=hours)))
        self.assertEqual(first, json.dumps(store["items"], sort_keys=True))

    def test_second_upload_arriving_later_adds_a_link_only(self):
        store = {"items": []}
        storage.merge(store, TWICE[1:], NOW)
        self.assertEqual([], storage.merge(store, TWICE, NOW + timedelta(hours=12)))
        [kept] = store["items"]
        self.assertEqual(TWICE[1]["id"], kept["id"], "the entry already shown stays")
        self.assertEqual(sorted(i["url"] for i in TWICE), links(kept))

    def test_saved_duplicates_are_cleaned_up_without_losing_a_link(self):
        saved = [dict(i, date=i["published"], first_seen="2026-11-29T22:55:00Z") for i in TWICE]
        saved.append(dict(video("ccccccccccc", "Another video"), date=NOW.isoformat(),
                          first_seen="2026-11-29T22:55:00Z"))
        store = {"items": saved}
        before = sorted(i["url"] for i in saved)
        self.assertEqual([], storage.merge(store, [], NOW))
        self.assertEqual(2, len(store["items"]))
        self.assertEqual(before, sorted(u for i in store["items"] for u in links(i)))

    def test_three_uploads_and_a_second_pass(self):
        three = [dict(video(c * 11, "Same", f"2026-11-24T0{n}:00:00Z"), date="x",
                      first_seen="2026-11-29T00:00:00Z") for n, c in enumerate("abc")]
        once = fold(three)
        self.assertEqual(1, len(once))
        self.assertEqual(3, len(links(once[0])))
        self.assertEqual(once, fold(once))

    def test_same_title_on_different_days_is_kept(self):
        store = {"items": []}
        storage.merge(store, [video("aaaaaaaaaaa", "Weekly trailer", "2026-11-23T23:59:59Z"),
                              video("bbbbbbbbbbb", "Weekly trailer", "2026-11-24T00:00:01Z")], NOW)
        self.assertEqual(2, len(store["items"]))
        self.assertFalse(any("also" in i for i in store["items"]))

    def test_different_titles_and_other_sources_are_left_alone(self):
        articles = [m.make_item("gohub", k, "Same headline", f"https://pokemongohub.net/{k}",
                                m.RUMOR, m.EVENTS, published=NOW) for k in ("a", "b")]
        store = {"items": []}
        storage.merge(store, articles + [video("aaaaaaaaaaa", "Dragon team?"),
                                         video("bbbbbbbbbbb", "Steel team?")], NOW)
        self.assertEqual(4, len(store["items"]))

    def test_one_run_alerts_once_and_page_data_keeps_both_links(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "site").mkdir()
        (root / "config.json").write_text(
            json.dumps({"sources": {"youtube": {"enabled": True}}}), encoding="utf-8")
        playlist = {"items": [{"snippet": {
            "title": "Twice", "publishedAt": "2026-11-25T17:00:00Z", "description": "",
            "resourceId": {"videoId": c * 11}}} for c in "ab"]}
        pages = {
            youtube.API + "channels?part=contentDetails&forHandle=@pokemongo": json.dumps(
                {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUabcdefghij"}}}]}),
            youtube.API + "playlistItems?part=snippet&maxResults=20&playlistId=UUabcdefghij":
                json.dumps(playlist),
        }
        sent = []
        original = alerts.send
        alerts.send = lambda items, env: sent.append(len(items))
        self.addCleanup(setattr, alerts, "send", original)
        storage.save_items(root / "data" / "items.json", {"version": 1, "updated": None,
                                                          "items": [other("official", "Old news")]})
        env = {"YOUTUBE_API_KEY": "k"}
        for hours in (0, 12):
            with redirect_stdout(StringIO()):
                run.run(root, env, fetcher=FakeFetcher(pages), now=NOW + timedelta(hours=hours))
        self.assertEqual([1, 0], sent)
        data = json.loads((root / "dist" / "data.json").read_text(encoding="utf-8"))
        [entry] = [i for i in data["items"] if i["source"] == "youtube"]
        self.assertEqual(2, len(links(entry)))


class VideoChains(unittest.TestCase):
    def dated(self, item):
        return dict(item, date=item["published"], first_seen=item["published"])

    def test_videos_never_link_only_to_each_other(self):
        pairs = [
            ("If you could build a team of only three Dragon-type Pokémon, which would you choose",
             "If you could build a team of only three Steel-type Pokémon, which would you choose"),
            ("Which Dragon-type Pokémon are your favorite? #GOWildArea",
             "Let us know in the comments which Dragon-type Pokémon are your favorite!"),
        ]
        for first, second in pairs:
            items = [self.dated(video("aaaaaaaaaaa", first)),
                     self.dated(video("bbbbbbbbbbb", second))]
            self.assertEqual([], chains.build_chains(items), first)

    def test_videos_still_link_to_news(self):
        news = other("official", "November 2026 Community Day: Pawniard")
        clips = [self.dated(video("aaaaaaaaaaa",
                                  "Pawniard will be featured during November Community Day!"))]
        [chain] = chains.build_chains([news, *clips])
        self.assertEqual({news["id"], clips[0]["id"]}, set(chain["items"]))


class Eyes(unittest.TestCase):
    def test_eyes_alone_are_a_tease(self):
        for title in ("👀", "👀 #PokemonGO", "👀👀 ✨ #GOWildArea #PokemonGO", "… 👀 !"):
            self.assertEqual(m.TEASE, tagging.official_label(title), title)

    def test_eyes_beside_real_news_are_not(self):
        for title in ("Costumed Machamp debuts 👀", "Look at this 👀", "#PokemonGO", "✨"):
            self.assertEqual(m.OFFICIAL, tagging.official_label(title), title)


if __name__ == "__main__":
    unittest.main()
