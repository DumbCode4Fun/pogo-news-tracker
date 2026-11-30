"""Collect events that are already over: python -m tracker backfill --since 2026-09-01

A one-off, run by hand. Leek Duck keeps its past event pages and lists them in
its sitemap; official event pages give their own dates and raid bosses. Only
names, times, bosses and links are kept, in data/past_events.json.
"""

import json
import re
from datetime import date, datetime, timedelta

from . import leekpage, officialpage
from .model import iso_utc, parse_iso_utc, safe_url
from .officialpage import MONTHS
from .schedule import PAST_FILE
from .sources import official
from .storage import write_text_atomic

SITEMAP = "https://leekduck.com/sitemap.xml"
NEWS = "https://pokemongo.com/news?no=1&nr={}"
NEWS_STEP = 30
MAX_NEWS_PAGES = 8
LEAD = timedelta(days=60)  # posts announce events this long before they start
MAX_EVENT_PAGES = 400


def candidate_pages(sitemap: str, since: date) -> list:
    """Event page addresses, without those whose name dates them before `since`."""
    found = []
    for url in re.findall(r"<loc>\s*(.*?)\s*</loc>", sitemap):
        if not safe_url(url, ("leekduck.com",)) or not re.search(r"/events/[^/]+/?$", url):
            continue
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        years = [int(y) for y in re.findall(r"20\d\d", slug)]
        if years and max(years) < since.year:
            continue
        month = re.search(rf"({'|'.join(MONTHS)})-(20\d\d)", slug)
        if month:
            named = (int(month[2]), MONTHS.index(month[1]) + 1)
            if named < (since.year, since.month):
                continue
        found.append(url)
    return found[:MAX_EVENT_PAGES]


def _over_or_running(start, end, since, now):
    return bool(start and end) and end[:10] >= since.isoformat() and start[:10] <= now[:10]


def entries(url, page, since, today) -> list:
    """The calendar entries one event page gives: one for each run of days."""
    if not page["title"]:
        return []
    slug = url.rstrip("/").rsplit("/", 1)[-1]
    found = []
    for number, (start, end) in enumerate(page["spans"]):
        if _over_or_running(start, end, since, today):
            ident = slug if number == 0 else f"{slug}#{number + 1}"
            found.append({"id": ident, "title": page["title"], "type": page["type"],
                          "start": start, "end": end, "url": url})
    return found


def collect(fetcher, now: datetime, since: date, report=print) -> dict:
    today = iso_utc(now)
    events, pages, posts, failed = [], {}, [], []

    urls = candidate_pages(fetcher.get_text(SITEMAP), since)
    report(f"{len(urls)} Leek Duck event pages to read")
    for number, url in enumerate(urls, 1):
        try:
            page = leekpage.parse(fetcher.get_text(url))
        except Exception as exc:
            failed.append(f"{url}: {type(exc).__name__}")
            continue
        events.extend(entries(url, page, since, today))
        if number % 25 == 0:
            report(f"  {number} read, {len(events)} kept")

    earliest = iso_utc(datetime(since.year, since.month, since.day, tzinfo=now.tzinfo) - LEAD)
    listed = {}
    for index in range(MAX_NEWS_PAGES):
        batch = official.parse(fetcher.get_text(NEWS.format(index * NEWS_STEP)))
        listed.update({i["url"]: i for i in batch})
        if min((i["published"] or today for i in batch)) < earliest:
            break
    wanted = [i for i in listed.values() if (i["published"] or "") >= earliest]
    report(f"{len(wanted)} official posts to read")
    for number, item in enumerate(sorted(wanted, key=lambda i: i["published"]), 1):
        try:
            details = officialpage.parse(fetcher.get_text(item["url"]),
                                         parse_iso_utc(item["published"]).date())
        except Exception as exc:
            failed.append(f"{item['url']}: {type(exc).__name__}")
            continue
        window = details["window"]
        if window and _over_or_running(window["start"], window["end"], since, today):
            pages[item["url"]] = details
            posts.append({"url": item["url"], "title": item["title"],
                          "date": item["published"]})
        if number % 25 == 0:
            report(f"  {number} read, {len(posts)} with dates")
    for line in failed:
        report(f"could not read {line}")
    return {"since": since.isoformat(), "checked": today[:10],
            "events": sorted(events, key=lambda e: (e["start"], e["id"])),
            "posts": sorted(posts, key=lambda p: p["date"]), "pages": pages}


def dump(content) -> str:
    """One event per line, so a later correction is a one-line change."""
    def rows(entries):
        return "[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n]"

    pages = "{\n" + ",\n".join(
        f"{json.dumps(url)}: {json.dumps(details, ensure_ascii=False)}"
        for url, details in sorted(content["pages"].items())) + "\n}"
    return (f'{{"since": {json.dumps(content["since"])}, "checked": '
            f'{json.dumps(content["checked"])},\n"events": {rows(content["events"])},\n'
            f'"posts": {rows(content["posts"])},\n"pages": {pages}}}\n')


def backfill(root, fetcher, now, since: date):
    content = collect(fetcher, now, since)
    write_text_atomic(root / "data" / PAST_FILE, dump(content))
    print(f"{len(content['events'])} past events and {len(content['posts'])} official posts "
          f"written to data/{PAST_FILE}")
