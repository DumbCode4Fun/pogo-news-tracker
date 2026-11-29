"""Downloaded content is hostile until proven otherwise."""

import json
import re
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tracker import model
from tracker.fetch import SameHostRedirects
from tracker.run import _public_error
from tracker.sources import SourceError, gohub, official, scrapedduck
from tracker import feeds

from . import samples

ROOT = Path(__file__).resolve().parent.parent
HOSTILE = '<img src=x onerror=alert(1)>"\'&{{7*7}}'
BAD_LINKS = [
    "javascript:alert(1)", "JAVASCRIPT:alert(1)", " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>", "vbscript:x", "file:///etc/passwd",
    "http://leekduck.com/events/x/", "//leekduck.com/x", "/events/x",
    "https://evil.test/x", "https://leekduck.com.evil.test/x", "https://evilleekduck.com/x",
    "https://leekduck.com@evil.test/x", "https://leekduck.com:8443/x",
    'https://leekduck.com/"onmouseover="x', "https://leekduck.com/<script>",
    "https://leekduck.com/a b", "https://leekduck.com\\@evil.test/",
    "https://leekduck.com/‮cod.exe", "https://leekduck.com/" + "a" * 700, "", None, 7,
]


class Links(unittest.TestCase):
    def test_hostile_links_are_refused(self):
        for url in BAD_LINKS:
            self.assertFalse(model.safe_url(url, ("leekduck.com",)), repr(url))

    def test_real_links_pass(self):
        for url in ("https://leekduck.com/events/x/", "https://www.leekduck.com/a?b=1&c=%20#d"):
            self.assertTrue(model.safe_url(url, ("leekduck.com",)), url)

    def test_each_source_may_only_link_home(self):
        events = [dict(samples.EVENTS[0]), dict(samples.EVENTS[1], link="https://evil.test/x")]
        self.assertEqual(1, len(scrapedduck.parse(json.dumps(events))))
        feed = samples.rss({"title": "Phish", "link": "https://evil.test/post/news/x/",
                            "date": "Wed, 25 Nov 2026 10:00:00 +0000"})
        self.assertEqual([], gohub.parse(feed))
        page = samples.OFFICIAL_PAGE.replace('href="/news/save-the-date-s30"',
                                             'href="/news/a&quot; onclick=&quot;x"')
        self.assertEqual(2, len(official.parse(page)))


class Text(unittest.TestCase):
    def test_markup_and_invisible_characters_are_removed(self):
        text = model.clean_text("A <script>alert(1)</script> ‮evil‬\x00\x1b title")
        self.assertEqual("A alert(1) evil title", text)

    def test_event_fields_are_checked(self):
        event = model.safe_event({"start": "<b>", "end": "2026-12-01T10:00:00.000Z",
                                  "type": "x\"><script>"})
        self.assertEqual({"start": None, "end": "2026-12-01T10:00:00.000Z", "type": "event"},
                         event)

    def test_titles_are_capped(self):
        item = model.make_item("official", "k", "word " * 500, "https://pokemongo.com/news/a",
                               model.OFFICIAL, model.EVENTS)
        self.assertLessEqual(len(item["title"]), model.TITLE_LIMIT)

    def test_log_lines_cannot_issue_workflow_commands(self):
        line = model.one_line("bad\n::add-mask::x\r\n::stop-commands::y")
        self.assertNotIn("\n", line)
        self.assertNotIn("::", line)

    def test_published_errors_hide_folder_names(self):
        error = OSError(f"cannot open {ROOT / 'data'} or {Path.home() / 'x'}")
        text = _public_error(error, ROOT)
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn(Path.home().name, text)


class Transport(unittest.TestCase):
    def redirect(self, to):
        request = urllib.request.Request("https://pokemongohub.net/feed/")
        return SameHostRedirects().redirect_request(request, None, 302, "Found", {}, to)

    def test_redirects_stay_on_the_same_secure_host(self):
        self.assertIsNotNone(self.redirect("https://pokemongohub.net/feed2/"))
        for target in ("https://evil.test/", "http://pokemongohub.net/feed/",
                       "ftp://pokemongohub.net/x"):
            with self.assertRaises(urllib.error.HTTPError, msg=target):
                self.redirect(target)

    def test_padded_or_encoded_doctype_is_refused(self):
        bomb = '<!DOCTYPE r [<!ENTITY a "aaaa">]><rss/>'
        for data in ((" " * 10 + "<!--" + "x" * 8000 + "-->" + bomb).encode(),
                     ('<?xml version="1.0" encoding="UTF-16"?>' + bomb).encode("utf-16")):
            with self.assertRaises(SourceError):
                feeds.parse(data)


class Code(unittest.TestCase):
    def test_nothing_can_execute_downloaded_data(self):
        banned = re.compile(r"\b(eval|exec|compile)\s*\(|\b(pickle|marshal|shelve|subprocess)\b"
                            r"|yaml\.|os\.system")
        for path in (ROOT / "tracker").rglob("*.py"):
            if path.name == "phone.py":
                continue  # runs adb; checked below
            found = [line for line in path.read_text(encoding="utf-8").splitlines()
                     if banned.search(line) and "re.compile(" not in line]
            self.assertEqual([], found, path.name)

    def test_the_phone_is_only_read(self):
        code = (ROOT / "tracker" / "phone.py").read_text(encoding="utf-8")
        self.assertEqual(1, code.count("subprocess.run("))
        self.assertNotIn("shell=True", code)
        for forbidden in ('"install"', '"uninstall"', '"push"', '"reboot"', '"root"',
                          '"input"', '"am"', '"rm"', '"settings"', '"kill-server"', '"monkey"'):
            self.assertNotIn(forbidden, code)

    def test_page_never_builds_markup_from_text(self):
        scripts = sorted((ROOT / "site").glob("*.js"))
        self.assertGreaterEqual(len(scripts), 5)
        for path in scripts:
            code = path.read_text(encoding="utf-8")
            self.assertIsNone(re.search(
                r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function"
                r"""|setAttribute\(["'](href|src|style)""", code), path.name)
        page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn("default-src 'self'", page)
        self.assertNotIn("unsafe-inline", page)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")

    def test_actions_are_pinned_to_commits(self):
        used = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(used)
        for action in used:
            self.assertRegex(action, r"^actions/[a-z-]+@[0-9a-f]{40}$")

    def test_only_the_save_job_can_write_code(self):
        self.assertIn("\npermissions: {}\n", self.text)
        self.assertEqual(1, len(re.findall(r"^\s+contents: write", self.text, re.M)))
        jobs = re.split(r"^  (?=[a-z]+:\n)", self.text.split("\njobs:\n")[1], flags=re.M)
        save = next(j for j in jobs if j.startswith("save:"))
        self.assertIn("contents: write", save)
        self.assertNotRegex(save, r"python|node ", "the writing job runs no project code")
        update = next(j for j in jobs if j.startswith("update:"))
        self.assertIn("persist-credentials: false", update)

    def test_schedule(self):
        self.assertIn('cron: "47 7,19 * * *"', self.text)
        self.assertIn('timezone: "Europe/Paris"', self.text)
        self.assertNotIn("pull_request", self.text)


if __name__ == "__main__":
    unittest.main()
