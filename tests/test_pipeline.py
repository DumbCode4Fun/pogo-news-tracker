import json
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path

from tracker import alerts, chains, model, run, storage
from tracker.sources import gohub, official, scrapedduck

from . import samples

ROOT = Path(__file__).resolve().parent.parent


def pages(**overrides):
    result = {
        official.URL: samples.OFFICIAL_PAGE,
        scrapedduck.URL: samples.EVENTS_JSON,
        gohub.FEEDS[0]: samples.GOHUB_MAIN,
        gohub.FEEDS[1]: samples.GOHUB_DATAMINE,
    }
    result.update(overrides)
    return {k: v for k, v in result.items() if v is not None}


HOME = {"official": "https://pokemongo.com/news/x", "scrapedduck": "https://leekduck.com/x",
        "gohub": "https://pokemongohub.net/x", "gamemaster": "https://github.com/x"}


def item(source, title, date, label=model.OFFICIAL, event=None, key=None):
    made = model.make_item(source, key or title, title, HOME[source], label,
                           model.EVENTS, event=event)
    return dict(made, date=date, first_seen=date)


class Merge(unittest.TestCase):
    def test_dates(self):
        store = {"items": []}
        added = storage.merge(store, scrapedduck.parse(samples.EVENTS_JSON), samples.NOW)
        by_title = {i["title"]: i for i in added}
        # Upcoming: news since the day it appeared. Already running: filed under its start.
        self.assertEqual("2026-11-29T19:00:00Z", by_title["Tropical Paradise"]["date"])
        self.assertEqual("2026-11-24T10:00:00Z",
                         by_title["Lugia in 5-star Raid Battles"]["date"])
        self.assertEqual("2026-11-29T19:00:00Z",
                         by_title["Clefable Super Mega Raid Day"]["date"])

    def test_known_items_are_refreshed_not_duplicated_or_removed(self):
        store = {"items": []}
        events = scrapedduck.parse(samples.EVENTS_JSON)
        storage.merge(store, events, samples.NOW)
        changed = dict(events[0], title="Tropical Paradise (extended)")
        later = samples.NOW + timedelta(hours=12)
        self.assertEqual([], storage.merge(store, [changed], later))
        self.assertEqual(3, len(store["items"]))
        kept = next(i for i in store["items"] if i["id"] == changed["id"])
        self.assertEqual("Tropical Paradise (extended)", kept["title"])
        self.assertEqual("2026-11-29T19:00:00Z", kept["first_seen"])
        self.assertEqual("2026-11-29T19:00:00Z", kept["date"])

    def test_damaged_store_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "items.json"
            path.write_text("{ broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                storage.load_items(path)


class Chains(unittest.TestCase):
    def test_datamine_to_announcement(self):
        items = [
            item("gamemaster", "New Pokémon data: Pyukumuku", "2026-10-03T10:00:00Z",
                 model.DATAMINE),
            item("official", "Pyukumuku arrives during Tropical Paradise",
                 "2026-11-20T10:00:00Z"),
            item("scrapedduck", "Tropical Paradise", "2026-11-25T10:00:00Z",
                 event={"start": "2026-12-01T10:00:00.000", "end": None, "type": "event"}),
        ]
        [chain] = chains.build_chains(items)
        self.assertEqual([i["id"] for i in items], chain["items"])
        self.assertEqual("Tropical Paradise", chain["title"])

    def test_datamine_does_not_link_to_earlier_news(self):
        items = [
            item("official", "Pyukumuku arrives soon", "2026-09-01T10:00:00Z"),
            item("gamemaster", "New Pokémon data: Pyukumuku", "2026-10-03T10:00:00Z",
                 model.DATAMINE),
        ]
        self.assertEqual([], chains.build_chains(items))

    def test_generic_event_names_link_nothing(self):
        items = [
            item("scrapedduck", "Super Mega Raid Day", "2026-11-01T10:00:00Z",
                 event={"type": "raid-day"}),
            item("gohub", "Clefable Super Mega Raid Day", "2026-11-02T10:00:00Z"),
            item("gohub", "Max Battle Day tips", "2026-11-02T10:00:00Z"),
        ]
        self.assertEqual([], chains.build_chains(items))

    def test_two_calendar_entries_stay_apart_and_old_news_stays_out(self):
        items = [
            item("scrapedduck", "Lugia Raid Hour", "2026-11-01T10:00:00Z",
                 event={"type": "raid-hour"}),
            item("scrapedduck", "Lugia Raid Day", "2026-11-02T10:00:00Z",
                 event={"type": "raid-day"}),
            item("gohub", "Lugia Raid Hour guide", "2025-01-02T10:00:00Z"),
        ]
        self.assertEqual([], chains.build_chains(items))


class Alerts(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.items = [item("official", f"News @everyone {n}", "2026-11-29T10:00:00Z", key=str(n))
                      for n in range(40)]

    def post(self, url, body, headers):
        self.sent.append((url, json.loads(body)))

    def test_off_without_settings(self):
        self.assertEqual([], alerts.send(self.items, {}, self.post))
        self.assertEqual([], self.sent)

    HOOK = "https://discord.com/api/webhooks/123/SECRET-part_x"

    def test_discord_and_phone(self):
        env = {"DISCORD_WEBHOOK_URL": self.HOOK, "NTFY_TOPIC": "my-topic"}
        self.assertEqual([], alerts.send(self.items, env, self.post))
        (_, discord), (ntfy_url, phone) = self.sent
        self.assertLessEqual(len(discord["content"]), 2000)
        self.assertEqual({"parse": []}, discord["allowed_mentions"])
        self.assertIn("and 30 more", discord["content"])
        self.assertEqual("https://ntfy.sh", ntfy_url)
        self.assertEqual("my-topic", phone["topic"])
        self.assertIn("and 30 more", phone["message"])

    def test_failure_never_prints_the_secret(self):
        def fail(url, body, headers):
            raise OSError(f"cannot reach {url}")

        output = StringIO()
        with redirect_stdout(output):
            failed = alerts.send(self.items, {"DISCORD_WEBHOOK_URL": self.HOOK,
                                              "NTFY_TOPIC": "SECRET-topic"}, fail)
        self.assertEqual(["discord", "ntfy"], failed)
        self.assertNotIn("SECRET", output.getvalue())

    def test_wrong_settings_send_nothing(self):
        with redirect_stdout(StringIO()):
            failed = alerts.send(self.items, {
                "DISCORD_WEBHOOK_URL": "https://evil.test/api/webhooks/1/x",
                "NTFY_TOPIC": "not a topic/../x"}, self.post)
        self.assertEqual(["discord", "ntfy"], failed)
        self.assertEqual([], self.sent)

    def test_test_alert(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(1, alerts.send_test({}, self.post))
            self.assertEqual([], self.sent)
            self.assertEqual(0, alerts.send_test({"NTFY_TOPIC": "my-topic"}, self.post))
        self.assertIn("Alerts are off", output.getvalue())
        self.assertIn("Test message", self.sent[0][1]["message"])
        self.assertNotIn("my-topic", output.getvalue())

    def test_real_sending_code_against_a_local_stand_in(self):
        received = []

        class StandIn(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((self.path, self.headers["User-Agent"], json.loads(body)))
                self.send_response(302 if self.path == "/moved" else 204)
                self.send_header("Location", "/elsewhere")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        alerts._post(base + "/hook", b'{"content": "x"}', {"Content-Type": "application/json"})
        with self.assertRaises(OSError):
            alerts._post(base + "/moved", b"{}", {})
        self.assertEqual(["/hook", "/moved"], [r[0] for r in received],
                         "a redirect must not be followed")
        self.assertEqual({"content": "x"}, received[0][2])
        self.assertTrue(received[0][1].startswith("PoGoNewsTracker/"))


class WholeRun(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        enabled = ("official", "scrapedduck", "gohub")
        (self.root / "config.json").write_text(json.dumps({"sources": {
            name: {"enabled": name in enabled}
            for name in (*enabled, "reddit", "gamemaster", "assets", "youtube", "appcompare")}}),
            encoding="utf-8")
        (self.root / "site").mkdir()
        (self.root / "site" / "index.html").write_text("<p>page</p>", encoding="utf-8")

    def run_once(self, served, now=samples.NOW, env=None, only=None):
        fetcher = samples.FakeFetcher(served)
        output = StringIO()
        with redirect_stdout(output):
            code = run.run(self.root, env or {}, only=only, fetcher=fetcher, now=now)
        data = json.loads((self.root / "dist" / "data.json").read_text(encoding="utf-8"))
        return code, data, fetcher, output.getvalue()

    def test_first_run_then_second_run(self):
        code, data, fetcher, _ = self.run_once(pages())
        self.assertEqual(0, code)
        self.assertEqual(8, len(data["items"]))
        self.assertTrue((self.root / "dist" / "index.html").exists())
        dates = [i["date"] for i in data["items"]]
        self.assertEqual(sorted(dates, reverse=True), dates)
        self.assertTrue(data["chains"])
        linked = {i["id"] for i in data["items"] if i["chain"]}
        self.assertEqual(linked, {i for c in data["chains"] for i in c["items"]})
        self.assertFalse(any("reddit" in u or "game_masters" in u for u in fetcher.asked),
                         "switched-off sources must not be contacted")
        _, again, _, output = self.run_once(pages(), samples.NOW + timedelta(hours=12))
        self.assertEqual(8, len(again["items"]))
        self.assertIn("0 new", output)

    def test_one_broken_source_does_not_stop_the_rest(self):
        self.run_once(pages())
        code, data, _, output = self.run_once(
            pages(**{official.URL: "<html>redesign</html>"}), samples.NOW + timedelta(hours=12),
            env={"GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": "owner/repo"})
        self.assertEqual(0, code)
        self.assertEqual(8, len(data["items"]), "saved items survive a broken source")
        status = data["sources"]["official"]
        self.assertFalse(status["ok"])
        self.assertEqual("2026-11-29T19:00:00Z", status["success"])
        self.assertTrue(data["sources"]["scrapedduck"]["ok"])
        self.assertIn("::warning::", output)
        self.assertEqual("https://github.com/owner/repo", data["repoUrl"])

    def test_all_sources_failing_fails_the_run_and_keeps_the_list(self):
        self.run_once(pages())
        before = (self.root / "data" / "items.json").read_text(encoding="utf-8")
        code, data, _, _ = self.run_once({}, samples.NOW + timedelta(hours=12))
        self.assertEqual(1, code)
        self.assertEqual(before, (self.root / "data" / "items.json").read_text(encoding="utf-8"))
        self.assertEqual(8, len(data["items"]))

    def test_alerts_only_for_fresh_news_after_the_first_run(self):
        sent = []
        original = alerts.send
        alerts.send = lambda items, env: sent.append([i["title"] for i in items])
        self.addCleanup(setattr, alerts, "send", original)
        self.run_once(pages(), only=["official"])
        self.assertEqual([], sent, "the first run must not alert about the whole backlog")
        self.run_once(pages(), samples.NOW + timedelta(hours=12), only=["gohub"])
        self.assertEqual([["Tropical Paradise Brings Pyukumuku to Pokémon GO"]], sent,
                         "the half-year-old datamine post is not news")


class Project(unittest.TestCase):
    def test_config_names_every_source(self):
        from tracker.sources import REGISTRY
        config = run.load_config(ROOT)
        self.assertEqual(set(REGISTRY), set(config["sources"]))
        self.assertFalse(config["sources"]["reddit"]["enabled"],
                         "reddit.com/robots.txt disallows automated access")

    def test_user_agent_carries_no_personal_details(self):
        from tracker.fetch import USER_AGENT
        self.assertNotIn("@", USER_AGENT)
        self.assertNotIn("github", USER_AGENT.lower())


if __name__ == "__main__":
    unittest.main()
