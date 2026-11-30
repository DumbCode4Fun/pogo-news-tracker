"""Details from event pages: dates and raid bosses.

Reads the official page of each recent event news post (bosses the calendar feed
may miss or contradict), and the Leek Duck page of any calendar entry the feed
gives without a date. Results are kept in data/event_pages.json; it adds no news
of its own.
"""

import json
from datetime import timedelta

from .. import leekpage, officialpage
from ..model import iso_utc, parse_iso_utc, safe_url
from ..storage import write_text_atomic
from . import Result, SourceError

NAME = "Event pages (dates and raid bosses)"
FILE = "event_pages.json"
MAX_READS = 30  # per run; the rest follow next time
MAX_AGE = timedelta(days=120)
FRESH = timedelta(days=10)  # a new post may still be corrected
AGAIN = timedelta(hours=11)  # about once per run


def load(path) -> dict:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        return {"official": dict(saved["official"]), "leekduck": dict(saved["leekduck"])}
    except FileNotFoundError:
        return {"official": {}, "leekduck": {}}


def _due(entry, published, now):
    """Whether a page is worth reading (again)."""
    if entry is None:
        return True
    if now - parse_iso_utc(entry["read"]) < AGAIN:
        return False
    window = entry.get("window") or entry
    end = str(window.get("end") or "")[:10]
    running = bool(end) and end >= (now - timedelta(days=1)).date().isoformat()
    return running or (published is not None and now - published < FRESH)


def _wanted(store, saved, now):
    """(kind, url, publication time) of the pages to read, most useful first."""
    found = []
    for item in store["items"]:
        if item["source"] == "scrapedduck":
            event = item.get("event") or {}
            url = item["url"]
            if not event.get("start") and safe_url(url, ("leekduck.com",)):
                if _due(saved["leekduck"].get(url), None, now):
                    found.append(("leekduck", url, None))
    official = sorted((i for i in store["items"] if i["source"] == "official"),
                      key=lambda i: i["date"], reverse=True)
    for item in official:
        published = parse_iso_utc(item["date"])
        url = item["url"]
        if now - published <= MAX_AGE and safe_url(url, ("pokemongo.com",)):
            if _due(saved["official"].get(url), published, now):
                found.append(("official", url, published))
    # Pages never read come before pages read again.
    found.sort(key=lambda page: page[1] in saved[page[0]])
    return found[:MAX_READS]


def fetch(context) -> Result:
    path = context.data_dir / FILE
    saved = load(path)
    wanted = _wanted(context.store, saved, context.now)
    failed = []
    for kind, url, published in wanted:
        try:
            page = context.fetcher.get_text(url)
            if kind == "official":
                entry = officialpage.parse(page, published.date())
            else:
                entry = leekpage.parse(page)
        except Exception as exc:  # one missing page must not stop the others
            failed.append(exc)
            continue
        saved[kind][url] = dict(entry, read=iso_utc(context.now))
    if wanted and len(failed) == len(wanted):
        raise SourceError(f"none of {len(wanted)} pages could be read: {failed[0]}")

    def save():
        write_text_atomic(path, json.dumps(saved, ensure_ascii=False, indent=1,
                                           sort_keys=True) + "\n")

    return Result([], save)
