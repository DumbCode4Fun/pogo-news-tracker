"""Official news from pokemongo.com/news.

The site has no RSS feed, but the news list is rendered on the server: each card
is a link to /news/<slug> holding a millisecond timestamp and a title.
"""

import re
from datetime import datetime, timezone
from html.parser import HTMLParser

from .. import tagging
from ..model import make_item
from . import Result, SourceError

NAME = "Pokémon GO news"
BASE = "https://pokemongo.com"
URL = BASE + "/news"

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
         "track", "wbr"}


class _NewsList(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cards = []
        self._card = None
        self._title_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = {k: (v or "") for k, v in attrs}
        if tag == "a" and attrs.get("href", "").startswith("/news/"):
            self._card = {"href": attrs["href"], "timestamp": None, "title": []}
            self._title_depth = 0
            return
        if self._card is None:
            return
        if tag == "pg-date-format":
            self._card["timestamp"] = attrs.get("timestamp")
        if tag in _VOID:
            return
        if self._title_depth:
            self._title_depth += 1
        elif "newsCardTitle" in attrs.get("class", ""):
            self._title_depth = 1

    def handle_endtag(self, tag):
        if self._card is None or tag in _VOID:
            return
        if tag == "a":
            self.cards.append(self._card)
            self._card = None
        elif self._title_depth:
            self._title_depth -= 1

    def handle_data(self, data):
        if self._card is not None and self._title_depth:
            self._card["title"].append(data)


def parse(page: str) -> list:
    parser = _NewsList()
    parser.feed(page)
    items, seen = [], set()
    for card in parser.cards:
        title = " ".join("".join(card["title"]).split())
        slug = card["href"].split("?")[0].split("#")[0].rstrip("/")
        if not title or slug in seen:
            continue
        seen.add(slug)
        published = None
        if re.fullmatch(r"[0-9]{12,14}", card["timestamp"] or ""):
            published = datetime.fromtimestamp(int(card["timestamp"]) / 1000, tz=timezone.utc)
        try:
            items.append(make_item(
                source="official",
                key=slug,
                title=title,
                url=BASE + slug,
                label=tagging.official_label(
                    title + " " + slug.replace("-", " ").replace("_", " ")),
                # The slug often names the subject when the headline is wordplay.
                topic=tagging.topic_for(
                    title, tags=[slug.split("/")[-1].replace("-", " ").replace("_", " ")]),
                published=published,
            ))
        except ValueError:
            continue  # a card with an unusable title or link
    if not items:
        raise SourceError("no news cards found; the page layout has probably changed")
    return items


def fetch(context) -> Result:
    return Result(parse(context.fetcher.get_text(URL)))
