"""The app comparison, on made-up app files and a stand-in for the phone."""

import gzip
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

from tracker import appcompare, chains, phone
from tracker import model as m
from tracker.sources import Context, SourceError
from tracker.sources import appcompare as source

from .samples import NOW

TEXT = {
    "pokemon_name_0001": "Bulbasaur",
    "move_name_0013": "Wrap",
    "raid_intro": "A raid is starting soon",
    "settings_title": "Settings",
}
ASSETS = ["Assets/AddressableAssets/Items/item_ball.png",
          "Assets/AddressableAssets/AttackMove/wrap.prefab"]


class AppCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.baseline = self.root / "baseline.json"
        self.entries = self.root / source.ENTRIES_FILE
        patcher = mock.patch.object(appcompare, "MIN_STRINGS", 2)
        patcher.start()
        self.addCleanup(patcher.stop)

    def apk(self, text=TEXT, assets=ASSETS, raw_text=None, name="base.apk"):
        path = self.root / name
        flat = [part for pair in text.items() for part in pair]
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(appcompare.TEXT_FILE, raw_text if raw_text is not None else
                             gzip.compress(json.dumps({"data": flat}).encode()))
            archive.writestr(appcompare.CATALOG_FILE,
                             json.dumps({"m_InternalIds": assets + ["{x}/y.bundle"]}))
        return path

    def compare(self, path, code, name=None):
        return appcompare.compare([path], {"name": name or f"0.{code}.0", "code": code},
                                  self.baseline, self.entries, NOW)

    def items(self):
        return source.fetch(Context(None, NOW, self.root, {})).items


class Compare(AppCase):
    def test_first_version_only_records_a_baseline(self):
        self.assertIn("Baseline recorded", self.compare(self.apk(), 1))
        self.assertFalse(self.entries.exists())
        self.assertEqual([], self.items())
        self.assertNotIn("A raid is starting soon", self.baseline.read_text(encoding="utf-8"),
                         "the baseline keeps fingerprints, not the game's text")

    def test_next_version_reports_what_is_new(self):
        self.compare(self.apk(), 1)
        newer = dict(TEXT, settings_title="Options", move_name_0615="Kowtow Cleave",
                     item_shiny_bait_name="Shiny Bait", move_name_9999=">+",
                     raid_new_1="Shadow raids now last longer", raid_new_2="Raid together")
        self.compare(self.apk(newer, ASSETS + [
            "Assets/AddressableAssets/Items/item_shiny_bait.png"]), 2)
        found = {i["title"]: i for i in self.items()}
        self.assertEqual({
            "New move added: Kowtow Cleave", "New item added: Shiny Bait",
            "2 new in-game texts about raids (app 0.2.0)",
            "1 new in-game text about moves (app 0.2.0)",
            "1 in-game texts reworded (app 0.2.0)",
            "1 new app asset in Items (app 0.2.0)",
        }, set(found))
        raids = found["2 new in-game texts about raids (app 0.2.0)"]
        self.assertIn("“Shadow raids now last longer”", raids["summary"])
        self.assertEqual((m.DATAMINE, m.RAIDS), (raids["label"], raids["topic"]))
        self.assertEqual("item_shiny_bait", found["1 new app asset in Items (app 0.2.0)"]["summary"])
        for item in found.values():
            self.assertLessEqual(len(item["summary"]), m.SUMMARY_LIMIT)
            self.assertTrue(item["url"].startswith("https://play.google.com/"))

    def test_published_text_is_limited_however_big_the_update(self):
        self.compare(self.apk(), 1)
        huge = dict(TEXT, **{f"area{n % 40}_key{n}": f"A rather long new sentence {n} " * 20
                             for n in range(3000)})
        huge.update({f"move_name_{n}": f"Move{'abcdefghij'[n % 10]} Name" for n in range(100, 200)})
        self.compare(self.apk(huge, ASSETS + [f"Assets/AddressableAssets/G{n}/f.png"
                                              for n in range(500)]), 2)
        items = self.items()
        limit = (appcompare.MAX_NAMED_ENTRIES + appcompare.MAX_TEXT_ENTRIES
                 + appcompare.MAX_ASSET_ENTRIES + 4)
        self.assertLessEqual(len(items), limit)
        self.assertLess(sum(len(i["summary"]) for i in items), limit * m.SUMMARY_LIMIT)

    def test_same_and_older_versions(self):
        self.compare(self.apk(), 5)
        self.assertIn("nothing to do", self.compare(self.apk(), 5))
        with self.assertRaises(appcompare.AppError):
            self.compare(self.apk(), 4)

    def test_entries_accumulate_without_repeats(self):
        self.compare(self.apk(), 1)
        second = dict(TEXT, raid_a="First new raid text")
        self.compare(self.apk(second), 2)
        self.compare(self.apk(dict(second, raid_b="Second new raid text")), 3)
        self.assertEqual(2, len({i["id"] for i in self.items()}))

    def test_bad_files_change_nothing(self):
        self.compare(self.apk(), 1)
        before = self.baseline.read_bytes()
        not_zip = self.root / "x.apk"
        not_zip.write_bytes(b"nope")
        bad = [not_zip, self.apk(raw_text=b"not gzip"),
               self.apk(raw_text=gzip.compress(b'{"data": ["odd"]}')),
               self.apk(raw_text=gzip.compress(b'{"data": [1, 2, 3, 4]}')),
               self.apk({"only": "one"})]
        for path in bad:
            with self.assertRaises(appcompare.AppError):
                self.compare(path, 2)
        self.assertEqual(before, self.baseline.read_bytes())
        self.assertFalse(self.entries.exists())

    def test_app_names_join_chains(self):
        self.compare(self.apk(), 1)
        self.compare(self.apk(dict(TEXT, move_name_0615="Kowtow Cleave")), 2)
        news = m.make_item("gohub", "k", "Kowtow Cleave arrives", "https://pokemongohub.net/x",
                           m.RUMOR, m.FEATURES)
        news.update(date="2026-12-05T10:00:00Z")
        entry = dict(self.items()[0], date="2026-11-29T19:00:00Z")
        [chain] = chains.build_chains([entry, news])
        self.assertEqual([entry["id"], news["id"]], chain["items"])

    def test_damaged_entry_file_is_reported(self):
        self.entries.write_text('[{"title": "x"}]', encoding="utf-8")
        with self.assertRaises(SourceError):
            self.items()


class FakeAdb:
    def __init__(self, paths="package:/data/app/~~ab==/com.x-1/base.apk\n", models=("WANTED",)):
        self.paths, self.models, self.calls = paths, models, []

    def __call__(self, adb, *args, timeout=60):
        self.calls.append(args)
        if args == ("devices",):
            return "List of devices attached\n" + "".join(
                f"serial{n}\tdevice\n" for n in range(len(self.models)))
        command = args[2:]
        if command[:2] == ("shell", "getprop"):
            return self.models[int(args[1][-1])] + "\n"
        if command[:3] == ("shell", "dumpsys", "package"):
            return "  versionCode=2026111602 minSdk=28\n  versionName=0.439.0\n"
        if command[:3] == ("shell", "pm", "path"):
            return self.paths
        if command[0] == "pull":
            Path(command[2]).write_bytes(b"apk")
            return ""
        raise AssertionError(f"unexpected command: {args}")


class Phone(unittest.TestCase):
    def test_reads_version_and_copies_files(self):
        run = FakeAdb(models=("OTHER", "WANTED"))
        device = phone.Phone("WANTED", adb="adb", run=run)
        self.assertEqual("serial1", device.serial, "other phones are left alone")
        self.assertEqual({"code": 2026111602, "name": "0.439.0"}, device.version())
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(1, len(device.copy_app(Path(folder))))

    def test_needs_exactly_one_matching_phone(self):
        for models in ((), ("OTHER",), ("WANTED", "WANTED")):
            with self.assertRaises(phone.PhoneError):
                phone.Phone("WANTED", adb="adb", run=FakeAdb(models=models))

    def test_hostile_file_paths_are_refused(self):
        for path in ("package:/data/app/x.apk; rm -rf /sdcard", "package:/sdcard/x.apk",
                     "package:/data/app/../../x.apk", ""):
            device = phone.Phone("WANTED", adb="adb", run=FakeAdb(paths=path))
            with tempfile.TemporaryDirectory() as folder, self.assertRaises(phone.PhoneError):
                device.copy_app(Path(folder))
            self.assertFalse(any("pull" in call for call in device.run.calls))


if __name__ == "__main__":
    unittest.main()
