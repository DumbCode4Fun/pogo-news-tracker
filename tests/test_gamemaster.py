import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tracker import gmschema
from tracker import model as m
from tracker.gmdiff import diff_to_items, snapshot
from tracker.sources import Context, SourceError, gamemaster

from .samples import NOW, FakeFetcher, move, other, pokemon

URL = "https://github.com/example/history"

OLD = [
    pokemon(1, "WAILMER"),
    pokemon(1, "WAILMER", "NORMAL"),
    move(13, "SURF"),
    move(13, "SURF", pvp=True),
    other("SOME_SETTINGS", value=1),
    other("GONE_SETTINGS", value=1),
]
NEW = [
    pokemon(1, "WAILMER", stats={"baseStamina": 100, "baseAttack": 120, "baseDefense": 100},
            cinematicMoves=["SURF", "BRINE"]),
    pokemon(1, "WAILMER", "NORMAL",
            stats={"baseStamina": 100, "baseAttack": 120, "baseDefense": 100},
            cinematicMoves=["SURF", "BRINE"]),
    pokemon(1, "WAILMER", "SUMMER_2027"),
    pokemon(771, "PYUKUMUKU"),
    move(13, "SURF"),
    move(13, "SURF", pvp=True, power=75),
    move(99, "SPLASHDOWN"),
    move(99, "SPLASHDOWN", pvp=True),
    {"templateId": "ITEM_SHINY_BAIT", "data": {"itemSettings": {"itemId": "ITEM_SHINY_BAIT"}}},
    other("SOME_SETTINGS", value=2),
    other("IAP_NEW_BUNDLE", value=1),
    other("AB_TEST_ONLY", value=1),
]


def titles(old, new):
    items = diff_to_items(snapshot(old), snapshot(new), "42", NOW, URL)
    return {i["title"]: i for i in items}


class Diff(unittest.TestCase):
    def test_readable_entries(self):
        found = titles(OLD, NEW)
        self.assertEqual(
            {
                "New Pokémon data: Pyukumuku",
                "New form data: Wailmer (Summer 2027)",
                "Stats changed: Wailmer",
                "Move pool changed: Wailmer",
                "New move added: Splashdown",
                "Move changed: Surf",
                "New item added: Shiny Bait",
                "Game files: 1 other entry added (Shop)",
                "Game files: 1 other entry changed (Features)",
                "Game files: 1 other entry removed (Features)",
            },
            set(found),
        )
        self.assertEqual("Attack 100 → 120", found["Stats changed: Wailmer"]["summary"])
        self.assertEqual("new charged moves: Brine",
                         found["Move pool changed: Wailmer"]["summary"])
        self.assertEqual("Trainer battles: power 60 → 75",
                         found["Move changed: Surf"]["summary"])
        self.assertIn("Raids and gyms: Water, power 65",
                      found["New move added: Splashdown"]["summary"])
        for item in found.values():
            self.assertEqual(m.DATAMINE, item["label"])
        self.assertEqual(m.ITEMS, found["New item added: Shiny Bait"]["topic"])

    def test_mega_and_shadow(self):
        found = titles(OLD, [
            pokemon(1, "WAILMER", shadow={"purificationStardustNeeded": 1},
                    tempEvoOverrides=[{"tempEvoId": "TEMP_EVOLUTION_MEGA"}]),
            *OLD[1:],
        ])
        self.assertEqual({"New Mega data: Wailmer", "Shadow data added: Wailmer"}, set(found))

    def test_identical_files_say_nothing(self):
        self.assertEqual({}, titles(OLD, OLD))

    def test_big_batches_are_grouped(self):
        added = [pokemon(n, f"MON{n}") for n in range(100, 130)]
        found = titles(OLD, OLD + added)
        self.assertEqual(["30 new Pokémon in the game files"], list(found))

    def test_topics_go_by_whole_words(self):
        found = titles(OLD, OLD + [other("EXTENDED_V0609_POKEMON_CHANDELURE"),
                                   other("RAID_SETTINGS"), other("TROY_DISK_LURE")])
        self.assertEqual({"Game files: 1 other entry added (Features)",
                          "Game files: 1 other entry added (Raids)",
                          "Game files: 1 other entry added (Items)"}, set(found))

    def test_each_batch_gets_its_own_ids(self):
        first = diff_to_items(snapshot(OLD), snapshot(NEW), "1", NOW, URL)
        second = diff_to_items(snapshot(OLD), snapshot(NEW), "2", NOW, URL)
        self.assertFalse({i["id"] for i in first} & {i["id"] for i in second})

    def test_numeric_ids_fall_back_to_template_names(self):
        newcomer = pokemon(999, "MYSTERY", pokemonId=999)
        self.assertIn("New Pokémon data: Mystery", titles(OLD, OLD + [newcomer]))


FIRST, SECOND, THIRD = "1795000000001", "1795000000002", "1795000000003"


class Source(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        # The sample files are tiny; the real size rules are tested separately.
        for target, name, value in ((gmschema, "MIN_TEMPLATES", 1),
                                    (gamemaster, "MAX_SIZE_RATIO", 10)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fetch(self, batch, content, stamp=None):
        pages = {gamemaster.BASE + "timestamp.json": stamp or json.dumps(
            {"batchId": batch, "uploadTime": "1795801892705"})}
        if content is not None:
            pages[gamemaster.BASE + "GAME_MASTER.json"] = (
                content if isinstance(content, (str, bytes)) else json.dumps(content))
        fetcher = FakeFetcher(pages)
        # A setting in config.json must not be able to redirect the download.
        context = Context(fetcher, NOW, self.data, {"base_url": "https://evil.test/"})
        return gamemaster.fetch(context), fetcher

    def stored(self):
        return (self.data / gamemaster.SNAPSHOT_FILE).read_bytes()

    def test_baseline_then_changes_then_nothing(self):
        result, _ = self.fetch(FIRST, OLD)
        self.assertEqual([], result.items)
        result.save()

        result, fetcher = self.fetch(FIRST, None)
        self.assertEqual([], result.items)
        self.assertEqual([gamemaster.BASE + "timestamp.json"], fetcher.asked,
                         "an unchanged file must not be downloaded again")

        result, _ = self.fetch(SECOND, NEW)
        self.assertEqual(10, len(result.items))
        self.assertEqual("2026-11-27T17:51:32Z", result.items[0]["published"])
        stored = gamemaster.load_snapshot(self.data / gamemaster.SNAPSHOT_FILE)
        self.assertEqual(FIRST, stored["batch_id"], "nothing is saved before the items are")
        result.save()
        stored = gamemaster.load_snapshot(self.data / gamemaster.SNAPSHOT_FILE)
        self.assertEqual(SECOND, stored["batch_id"])
        self.assertEqual(snapshot(NEW), stored["templates"])

    def test_bad_files_are_rejected_and_change_nothing(self):
        self.fetch(SECOND, NEW)[0].save()
        before = self.stored()
        bad = {
            "truncated": NEW[:2],
            "not json": "<html>rate limited</html>",
            "not a list": {"templateId": "x"},
            "script in a move name": NEW + [move(7, "X", movementId="<script>alert(1)</script>")],
        }
        for reason, content in bad.items():
            with self.assertRaises(SourceError, msg=reason):
                self.fetch(THIRD, content)
        with self.assertRaises(SourceError, msg="older batch"):
            self.fetch(FIRST, OLD)
        with self.assertRaises(SourceError, msg="hostile timestamp"):
            self.fetch(THIRD, NEW, stamp='{"batchId": "::warning::x"}')
        self.assertEqual(before, self.stored())

    def test_oversized_download_is_refused(self):
        with mock.patch.object(gmschema, "FILE_MAX_BYTES", 100):
            with self.assertRaises(ValueError):
                self.fetch(FIRST, OLD)


class Schema(unittest.TestCase):
    def load(self, content):
        with mock.patch.object(gmschema, "MIN_TEMPLATES", 1):
            raw = content if isinstance(content, bytes) else json.dumps(content).encode()
            return gmschema.load(raw)

    def test_sample_passes(self):
        self.assertEqual(len(NEW), len(self.load(NEW)))

    def test_real_size_limits(self):
        with self.assertRaises(gmschema.SchemaError):
            gmschema.load(json.dumps(NEW).encode())

    def test_every_violation_rejects_the_file(self):
        deep = value = {}
        for _ in range(40):
            value["x"] = {}
            value = value["x"]
        good = other("FINE", a=1)
        cases = {
            "extra key": [dict(good, script="x")],
            "bad id": [other("A B<")],
            "repeated id": [good, good],
            "id mismatch": [{"templateId": "A", "data": {"templateId": "B"}}],
            "too deep": [other("DEEP", tree=deep)],
            "huge text": [other("BLOB", blob="A" * 100_000)],
            "type name with markup": [pokemon(1, "A", type="<img src=x>")],
            "stat as text": [pokemon(1, "A", stats={"baseAttack": "100"})],
            "absurd power": [move(1, "A", power=10**12)],
            "moves not a list": [pokemon(1, "A", quickMoves="SURF")],
            "settings not an object": [{"templateId": "A", "data": {"moveSettings": "x"}}],
            "bad utf-8": b'[{"templateId":"\xff","data":{}}]',
            "NaN": b'[{"templateId":"A","data":{"x":NaN}}]',
            "Infinity": b'[{"templateId":"A","data":{"x":1e999}}]',
            "repeated key": b'[{"templateId":"A","templateId":"A","data":{}}]',
            "nesting bomb": b"[" * 200_000,
        }
        for reason, content in cases.items():
            with self.assertRaises(gmschema.SchemaError, msg=reason):
                self.load(content)


if __name__ == "__main__":
    unittest.main()
