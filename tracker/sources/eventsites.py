"""Announcements on official event pages (pokemongo.com/gotour and the like).

Big events have their own pages, and what is new about them is announced there,
not in the news list. Each page has a "What's New" block of headlined
paragraphs. This source lists a headline as an official item the first time it
appears, so an announcement made by editing the page shows up as news.

Which pages: the header of the news list links to the featured event's page
(for example /en/gotour). That page, and the pages it links to one level down,
are read. The first run lists every headline that is already there.
"""

import json
import re

from .. import tagging
from ..model import SUMMARY_LIMIT, clean_text, make_item, safe_url, truncate
from ..storage import write_text_atomic
from . import Result, SourceError

NAME = "Official event pages"
BASE = "https://pokemongo.com"
NEWS = BASE + "/news"
STATE_FILE = "eventsites_state.json"
MAX_PAGES = 6
MAX_HEADLINES = 8  # per page and run
_HUB = re.compile(r"/en/(go[a-z]+)")
_SUBPAGE = re.compile(r"/(go[a-z]+)/([a-z][a-z-]{1,30})")
_NOT_EVENTS = {"/en/code-redemption", "/en/events", "/en/store", "/en/seasons", "/en/news"}


_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S)
_LINK = re.compile(r'href="([^"#]*)"')
_TARGET = re.compile(r'data-target="#([a-z0-9-]+)"')
_HEADLINE = re.compile(
    r'<div class="[^"]*size:heading-[23][^"]*">(.*?)</div>', re.S)
_PARAGRAPH = re.compile(
    r'<p(?:\s[^>]*)?>(.*?)</p>|<div class="[^"]*size:body[^"]*">(.*?)</div>', re.S)


def _region(page: str) -> str:
    """The "What's New" part: from its block to the block the page's menu lists next."""
    begin = page.find('id="whats-new"')
    if begin < 0:
        return ""
    targets = _TARGET.findall(page)
    after = targets[targets.index("whats-new") + 1] if "whats-new" in targets[:-1] else None
    stop = page.find(f'id="{after}"', begin) if after else -1
    return page[begin:stop if stop > begin else begin + 40000]


def parse(page: str) -> dict:
    """{"title", "announcements": [(headline, text)], "links": [...]}."""
    region = _region(page)
    heads = list(_HEADLINE.finditer(region))
    announcements = []
    for number, head in enumerate(heads):
        stop = heads[number + 1].start() if number + 1 < len(heads) else len(region)
        words = (clean_text(a or b) for a, b in _PARAGRAPH.findall(region[head.end():stop]))
        text = " ".join(w for w in words if w and not w.startswith("*"))
        headline = clean_text(head[1])
        if headline:
            announcements.append((headline, text.strip()))
    title = _TITLE.search(page)
    return {
        "title": clean_text(title[1]).split(" — ")[0].strip() if title else "",
        "announcements": announcements,
        "links": [href for href in _LINK.findall(page)],
    }


def discover(news_page: str) -> list:
    """The featured event's page, from the header of the news list."""
    hubs = []
    for link in _LINK.findall(news_page):
        found = _HUB.fullmatch(link)
        if found and link not in _NOT_EVENTS and link not in hubs:
            hubs.append(link)
    return [BASE + link for link in hubs]


def _subpages(root: str, links) -> list:
    """Pages one level below an event's page, such as /gotour/global."""
    folder = root.rsplit("/", 1)[-1]
    found = []
    for link in links:
        match = _SUBPAGE.fullmatch(link.replace("/en/", "/", 1) if link.startswith("/en/") else link)
        if match and match[1] == folder and match[2] not in ("tickets", "gameplay"):
            url = f"{BASE}/{folder}/{match[2]}"
            if url not in found:
                found.append(url)
    return found


def _state(path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def fetch(context) -> Result:
    path = context.data_dir / STATE_FILE
    saved = _state(path)
    hubs = discover(context.fetcher.get_text(NEWS))
    if not hubs:
        raise SourceError("no event page is linked from the news list; the layout has "
                          "probably changed")
    pages, read = [], {}
    for hub in hubs[:2]:
        pages.append(hub)
        try:
            hub_page = context.fetcher.get_text(hub)
        except OSError:
            continue
        read[hub] = parse(hub_page)
        pages += [u for u in _subpages(hub, read[hub]["links"]) if u not in pages]
    items, now_state, failed = [], dict(saved), 0
    for url in pages[:MAX_PAGES]:
        try:
            page = read.get(url) or parse(context.fetcher.get_text(url))
        except OSError:
            failed += 1
            continue
        if not page["announcements"]:
            continue
        known = set(saved.get(url, []))
        now_state[url] = [headline for headline, _ in page["announcements"]]
        for headline, text in page["announcements"][:MAX_HEADLINES]:
            if headline in known or not safe_url(url, ("pokemongo.com",)):
                continue
            title = f"{page['title'] or 'Pokémon GO event'}: {headline}"
            try:
                items.append(make_item(
                    "eventsites", f"{url}#{headline}", title, url,
                    tagging.official_label(title), tagging.topic_for(title),
                    summary=truncate(text, SUMMARY_LIMIT)))
            except ValueError:
                continue
    if not any(page for page in now_state.values()) and failed:
        raise SourceError("the event pages could not be read")

    def save():
        write_text_atomic(path, json.dumps(now_state, ensure_ascii=False, indent=1,
                                           sort_keys=True) + "\n")

    return Result(items, save)
