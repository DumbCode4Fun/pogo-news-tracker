"""Game images, YouTube, the track record and the optional Claude summaries."""

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

from tracker import chains, record, summarize
from tracker import model as m
from tracker.sources import Context, SourceError, assets, youtube

from .samples import NOW, FakeFetcher

SHAS = [f"{n:040x}" for n in range(1, 9)]


def listing(*numbers, merges=()):
    return json.dumps([
        {"sha": SHAS[n], "commit": {"committer": {"date": f"2026-10-0{n + 1}T10:00:00Z"}},
         "parents": [{}, {}] if n in merges else [{}]} for n in numbers])


def files(*entries):
    return json.dumps({"files": [{"filename": f, "status": s} for f, s in entries]})


class Images(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        (self.data / "gm_snapshot.json").write_text(
            '{"templates":{\n"V0025_POKEMON_PIKACHU":{},\n"V0025_POKEMON_PIKACHU_COSTUME":{}\n}}',
            encoding="utf-8")

    def fetch(self, commits, details=(), env=None):
        pages = {f"{assets.API}?per_page={assets.MAX_COMMITS}": commits}
        pages.update({f"{assets.API}/{SHAS[n]}": body for n, body in dict(details).items()})
        fetcher = FakeFetcher(pages)
        with redirect_stdout(StringIO()):
            result = assets.fetch(Context(fetcher, NOW, self.data, {}, env or {}))
        if result.save:
            result.save()
        return result.items, fetcher

    def test_start_then_new_images_then_nothing(self):
        self.assertEqual([], self.fetch(listing(1, 0))[0])
        detail = files(
            ("Images/Pokemon - 256x256/Addressable Assets/pm25.fHALLOWEEN_2026.icon.png", "added"),
            ("Images/Pokemon - 256x256/Addressable Assets/pm25.fHALLOWEEN_2026.s.icon.png", "added"),
            ("Images/Stickers/sticker_pumpkin.png", "added"),
            ("Images/Stickers/changed.png", "modified"),
            ("Texts/notes.txt", "added"))
        items, fetcher = self.fetch(listing(3, 2, 1, 0, merges=(3,)), {2: detail})
        self.assertEqual({"1 new Pokémon image in the game files",
                          "1 new sticker image in the game files"}, {i["title"] for i in items})
        pokemon = next(i for i in items if i["topic"] == m.POKEMON)
        self.assertEqual("Pikachu (Halloween 2026)", pokemon["summary"])
        self.assertEqual(m.DATAMINE, pokemon["label"])
        self.assertEqual(2, len(fetcher.asked), "the merge commit is not opened")
        self.assertEqual([], self.fetch(listing(3, 2, 1, 0))[0])

    def test_a_late_arriving_older_commit_is_not_missed(self):
        self.fetch(listing(4, 1))
        items, _ = self.fetch(listing(4, 3, 1),
                              {3: files(("Images/Stamps/stamp_x.png", "added"))})
        self.assertEqual(1, len(items))

    def test_bad_answers_are_reported(self):
        for body in ("<html>", '{"message": "rate limited"}', '[{"sha": "zz"}]', "[]"):
            with self.assertRaises(SourceError, msg=body):
                self.fetch(body)


class YouTube(unittest.TestCase):
    def playlist(self, *videos):
        return {"items": [{"snippet": {
            "title": title, "publishedAt": "2026-11-25T17:00:00Z", "description": "Intro\n\nmore",
            "resourceId": {"videoId": video}}} for video, title in videos]}

    def test_videos_become_official_items(self):
        items = youtube.parse(self.playlist(
            ("abcdefghijk", "Something is coming…"), ("bcdefghijkl", "Raid Day trailer"),
            ("bad id!", "ignored")))
        self.assertEqual([m.TEASE, m.OFFICIAL], [i["label"] for i in items])
        self.assertEqual("Intro", items[0]["summary"])
        self.assertEqual("https://www.youtube.com/watch?v=abcdefghijk", items[0]["url"])

    def test_key_travels_in_a_header_only(self):
        pages = {
            youtube.API + "channels?part=contentDetails&forHandle=@pokemongo": json.dumps(
                {"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UUabcdefghij"}}}]}),
            youtube.API + "playlistItems?part=snippet&maxResults=20&playlistId=UUabcdefghij":
                json.dumps(self.playlist(("abcdefghijk", "Trailer"))),
        }
        fetcher = FakeFetcher(pages)
        result = youtube.fetch(Context(fetcher, NOW, Path("."), {},
                                       {"YOUTUBE_API_KEY": "SECRET"}))
        self.assertEqual(1, len(result.items))
        self.assertFalse(any("SECRET" in url for url in fetcher.asked))

    def test_without_a_key_it_says_so(self):
        with self.assertRaises(SourceError):
            youtube.fetch(Context(FakeFetcher({}), NOW, Path("."), {}))


def item(source, title, date, label, home):
    made = m.make_item(source, title, title, home, label, m.EVENTS)
    return dict(made, date=date, first_seen=date)


class TrackRecord(unittest.TestCase):
    def test_counts_early_claims_that_were_announced(self):
        hub = "https://pokemongohub.net/x"
        official = "https://pokemongo.com/news/x"
        items = [
            item("gohub", "Leak: Pyukumuku Tropical Paradise", "2026-10-01T10:00:00Z", m.LEAK, hub),
            item("official", "Tropical Paradise brings Pyukumuku", "2026-11-01T10:00:00Z",
                 m.OFFICIAL, official),
            item("gohub", "Leak: Kowtow something else", "2026-10-02T10:00:00Z", m.LEAK, hub),
            item("gohub", "Datamine: Lugia Kyogre gathering", "2026-11-05T10:00:00Z", m.DATAMINE, hub),
            item("official", "Lugia Kyogre gathering", "2026-11-01T10:00:00Z", m.OFFICIAL, official),
            item("gamemaster", "27 moves changed", "2026-10-02T10:00:00Z", m.DATAMINE,
                 "https://github.com/x"),
        ]
        found = record.track_record(items, chains.build_chains(items))
        self.assertEqual([{"source": "gohub", "label": m.LEAK, "claims": 2, "announced": 1}],
                         found, "claims made after the announcement and unlinkable ones are left out")


class ApiError(Exception):
    def __init__(self, message="boom", status_code=400):
        super().__init__(message)
        self.message, self.status_code = message, status_code


def sdk(replies):
    """A stand-in for the anthropic package that answers from a list."""
    calls = []

    class APIStatusError(ApiError):
        pass

    class APIConnectionError(Exception):
        pass

    errors = {name: type(name, (APIStatusError,), {}) for name in
              ("BadRequestError", "AuthenticationError", "PermissionDeniedError",
               "NotFoundError", "RateLimitError")}

    def create(**request):
        calls.append(request)
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, str) and reply in {*errors, "APIConnectionError"}:
            raise (errors.get(reply) or APIConnectionError)(f"{reply} sk-SECRET")
        if isinstance(reply, Exception):
            raise reply
        text, stop = reply if isinstance(reply, tuple) else (reply, "end_turn")
        return SimpleNamespace(
            stop_reason=stop, model=request["model"],
            usage=SimpleNamespace(input_tokens=100, output_tokens=40),
            content=[SimpleNamespace(type="thinking", thinking=""),
                     SimpleNamespace(type="text", text=text)])

    messages = SimpleNamespace(create=create)
    client = SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=messages))
    return SimpleNamespace(Anthropic=lambda **kwargs: client, calls=calls,
                           APIStatusError=APIStatusError,
                           APIConnectionError=APIConnectionError, **errors)


GOOD = json.dumps({"summary": "A new move appears in the files.", "suggested_label": "Leak"})
ON = {"claude": {"enabled": True}}
KEY = {"ANTHROPIC_API_KEY": "sk-SECRET"}


class Summaries(unittest.TestCase):
    def items(self, count=3, source="gohub", age=0):
        when = m.iso_utc(NOW - timedelta(days=age))
        home = {"gohub": "https://pokemongohub.net/x",
                "official": "https://pokemongo.com/news/x"}[source]
        return [dict(item(source, f"Story {n}", when, m.RUMOR, home), summary="words")
                for n in range(count)]

    def run_it(self, items, replies=(GOOD,), config=ON, env=KEY):
        fake = sdk(list(replies))
        output = StringIO()
        with redirect_stdout(output):
            done = summarize.summarize(items, config, env, NOW, sdk=fake)
        self.assertNotIn("SECRET", output.getvalue())
        return done, fake.calls, output.getvalue()

    def test_off_unless_enabled_and_keyed(self):
        for config, env in (({}, KEY), ({"claude": {"enabled": False}}, KEY),
                            ({"claude": {"enabled": "yes"}}, KEY), (ON, {})):
            items = self.items()
            self.assertEqual((0, []), self.run_it(items, config=config, env=env)[:2])
            self.assertFalse(any("ai" in i for i in items))

    def test_adds_a_suggestion_without_changing_the_item(self):
        items = self.items(1)
        before = dict(items[0])
        done, [request], output = self.run_it(items)
        self.assertEqual(1, done)
        self.assertEqual({"summary": "A new move appears in the files.", "label": m.LEAK,
                          "model": "claude-opus-5-5"}, items[0].pop("ai"))
        self.assertEqual(before, items[0])
        self.assertEqual("default", request["fallbacks"])
        self.assertNotIn("tools", request)
        self.assertIn("100 input and 40 output tokens", output)

    def test_cheaper_model_sends_no_fallback_setting(self):
        config = {"claude": {"enabled": True, "model": "claude-haiku-5-5"}}
        [request] = self.run_it(self.items(1), config=config)[1]
        self.assertEqual("claude-haiku-5-5", request["model"])
        self.assertNotIn("fallbacks", request)
        self.assertNotIn("betas", request)

    def test_spending_is_capped_and_only_fresh_items_count(self):
        config = {"claude": {"enabled": True, "max_items_per_run": 10_000}}
        calls = self.run_it(self.items(80), config=config)[1]
        self.assertEqual(summarize.HARD_LIMIT_PER_RUN, len(calls))
        self.assertEqual([], self.run_it(self.items(3, age=5))[1])
        self.assertEqual([], self.run_it(self.items(3, source="official"))[1])
        items = self.items(1)
        self.run_it(items)
        self.assertEqual([], self.run_it(items)[1], "nothing is paid for twice")

    def test_unusable_replies_are_dropped(self):
        for reply in ("not json", "{}", json.dumps({"summary": "x", "suggested_label": "Gossip"}),
                      json.dumps({"summary": "See https://evil.test", "suggested_label": "Leak"}),
                      json.dumps({"summary": "", "suggested_label": "Leak"}),
                      (GOOD, "refusal"), (GOOD, "max_tokens")):
            items = self.items(1)
            self.assertEqual(0, self.run_it(items, [reply])[0], reply)
            self.assertNotIn("ai", items[0])

    def test_account_problems_stop_at_once(self):
        for error in ("AuthenticationError", "PermissionDeniedError", "NotFoundError",
                      "RateLimitError", "APIConnectionError"):
            done, calls, output = self.run_it(self.items(), [error])
            self.assertEqual((0, 1), (done, len(calls)), error)
            self.assertIn("warning", output)

    def test_one_rejected_request_does_not_stop_the_rest(self):
        done, calls, _ = self.run_it(self.items(), ["BadRequestError", GOOD, GOOD])
        self.assertEqual((2, 3), (done, len(calls)))

    def test_any_surprise_is_contained(self):
        done, _, output = self.run_it(self.items(), [RuntimeError("sk-SECRET")])
        self.assertEqual(0, done)
        self.assertIn("RuntimeError", output)


if __name__ == "__main__":
    unittest.main()
