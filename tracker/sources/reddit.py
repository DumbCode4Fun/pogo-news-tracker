"""r/TheSilphRoad, through Reddit's Atom feed.

Switched off in config.json: reddit.com/robots.txt disallows all automated
access (checked 2026-11-29). Enable it only after deciding that this is
acceptable, or after getting official API access. This code is tested against
sample data only and has never been run against Reddit.
"""

import re

from .. import feeds, tagging
from ..model import POKEMON, make_item
from . import Result, SourceError

NAME = "r/TheSilphRoad"
URL = "https://www.reddit.com/r/TheSilphRoad/.rss"

_FOOTER = re.compile(r"submitted by.*$", re.DOTALL)


def parse(data: bytes) -> list:
    items = []
    for entry in feeds.parse(data):
        title, link = entry["title"].strip(), entry["link"]
        if not title or not link:
            continue
        text = re.sub(r"<[^>]+>", " ", entry["summary"])
        try:
            items.append(make_item(
                source="reddit",
                key=link,
                title=title,
                url=link,
                label=tagging.community_label(title, entry["tags"]),
                topic=tagging.topic_for(title, default=POKEMON),
                published=entry["published"],
                summary=_FOOTER.sub("", text),
            ))
        except ValueError:
            continue
    if not items:
        raise SourceError("feed has no entries")
    return items


def fetch(context) -> Result:
    return Result(parse(context.fetcher.get(URL)))
