"""Researched past datamines: the rules they must meet and how they reach the page."""

import copy
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from tracker import build, findings, run
from tracker import model as m
from tracker.sources import official

from . import samples

ROOT = Path(__file__).resolve().parent.parent

GOOD = {
    "id": "sample-finding", "feature": "Raids", "kind": "Datamine", "topic": "Raids",
    "date": "2026-05-06", "title": "A raid type in the files", "summary": "Words.",
    "status": "unannounced", "note": "Nothing official found.",
    "sources": [{"name": "Pokémon GO Hub", "date": "2026-05-06",
                 "url": "https://pokemongohub.net/post/news/x/"}],
}
LATER = [{"name": "Pokémon GO news", "date": "2026-05-30", "title": "It is here",
          "url": "https://pokemongo.com/news/x"}]


def write(folder, *entries, checked="2026-11-29"):
    (folder / findings.FILE).write_text(
        json.dumps({"checked": checked, "findings": list(entries)}), encoding="utf-8")


class Rules(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)

    def load(self, **changes):
        entry = dict(copy.deepcopy(GOOD), **changes)
        write(self.data, entry)
        return findings.load(self.data)["items"][0]

    def test_a_good_finding(self):
        item = self.load(status="live", followups=LATER)
        self.assertEqual("2026-05-06T12:00:00Z", item["date"], "the day it was reported")
        self.assertEqual("", item["first_seen"], "never newer than anyone's last visit")
        self.assertEqual("live", item["finding"]["status"])
        self.assertEqual("It is here", item["finding"]["followups"][0]["title"])

    def test_no_file_is_fine(self):
        self.assertEqual([], findings.load(self.data)["items"])

    def test_broken_rules_reject_the_file(self):
        source = GOOD["sources"][0]
        bad = {
            "no source": {"sources": []},
            "released without proof": {"status": "live"},
            "announced without proof": {"status": "announced"},
            "teased without proof": {"status": "teased"},
            "unlisted site": {"sources": [dict(source, url="https://evil.test/x")]},
            "script link": {"sources": [dict(source, url="javascript:alert(1)")]},
            "source without a date": {"sources": [dict(source, date="May")]},
            "source from the future": {"sources": [dict(source, date="2027-01-01")]},
            "dated after its source": {"date": "2026-06-01"},
            "impossible date": {"date": "2026-02-31"},
            "unknown status": {"status": "rumoured"},
            "official is not a finding": {"kind": m.OFFICIAL},
            "long summary": {"summary": "x" * (m.SUMMARY_LIMIT + 1)},
            "no note": {"note": " "},
            "bad id": {"id": "A B"},
            "follow-up without title": {"status": "live",
                                        "followups": [dict(LATER[0], title="")]},
        }
        for reason, changes in bad.items():
            with self.assertRaises(findings.FindingError, msg=reason):
                self.load(**changes)
        for text in ("{", '{"findings": []}', '{"checked": "2026-11-29", "findings": 3}'):
            (self.data / findings.FILE).write_text(text, encoding="utf-8")
            with self.assertRaises(findings.FindingError, msg=text):
                findings.load(self.data)
        write(self.data, GOOD, GOOD)
        with self.assertRaises(findings.FindingError):
            findings.load(self.data)


class OnThePage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "site").mkdir()
        (self.root / "data").mkdir()
        (self.root / "config.json").write_text(
            json.dumps({"sources": {"official": {"enabled": True}}}), encoding="utf-8")

    def test_findings_reach_the_page_but_not_the_list_alerts_or_chains(self):
        write(self.root / "data", dict(GOOD, title="Tropical Paradise raid files"))
        sent = []
        from tracker import alerts
        original = alerts.send
        alerts.send = lambda items, env: sent.extend(items)
        self.addCleanup(setattr, alerts, "send", original)
        fetcher = samples.FakeFetcher({official.URL: samples.OFFICIAL_PAGE})
        for _ in range(2):
            with redirect_stdout(StringIO()):
                run.run(self.root, {}, fetcher=fetcher, now=samples.NOW)
        data = json.loads((self.root / "dist" / "data.json").read_text(encoding="utf-8"))
        [found] = [i for i in data["items"] if i.get("finding")]
        self.assertIsNone(found["chain"])
        self.assertIsNone(found["about"])
        self.assertEqual("2026-11-29", data["findingsChecked"])
        saved = (self.root / "data" / "items.json").read_text(encoding="utf-8")
        self.assertNotIn("sample-finding", saved)
        self.assertNotIn("Tropical Paradise raid files", saved)
        self.assertEqual([], sent)
        self.assertNotIn("findings", [r["source"] for r in data["record"]])

    def test_a_bad_file_does_not_stop_the_news(self):
        write(self.root / "data", dict(GOOD, status="live"))
        output = StringIO()
        with redirect_stdout(output):
            data = build.build(self.root, {"updated": None, "items": []}, {}, {"sources": {}})
        self.assertEqual([], data["items"])
        self.assertIn("past findings left out", output.getvalue())


class CommittedFile(unittest.TestCase):
    def test_every_researched_finding_meets_the_rules(self):
        loaded = findings.load(ROOT / "data")
        self.assertGreaterEqual(len(loaded["items"]), 20)
        for item in loaded["items"]:
            found = item["finding"]
            self.assertTrue(found["sources"], item["title"])
            if found["status"] != "unannounced":
                self.assertTrue(found["followups"], item["title"])
        titles = " ".join(i["title"] + i["finding"]["feature"] for i in loaded["items"])
        for example in ("Ultra Burst", "Silvally", "WorldwidePokestop", "World Raids",
                        "real-world places"):
            self.assertIn(example, titles)


if __name__ == "__main__":
    unittest.main()
