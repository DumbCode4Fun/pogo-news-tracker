"""Pokémon GO Hub: the main feed plus the datamine tag feed."""

import re
from datetime import timedelta

from .. import feeds, tagging
from ..model import POKEMON, SUMMARY_LIMIT, clean_text, make_item, one_line
from . import Result, SourceError

NAME = "Pokémon GO Hub"
FEEDS = [
    "https://pokemongohub.net/feed/",
    "https://pokemongohub.net/post/tag/datamine/feed/",
]
MAX_AGE_DAYS = 365

# The site also covers other Pokémon games.
_OTHER_GAME_SECTIONS = re.compile(
    r"/post/(tcg|tcg-pocket|sleep|unite|champions|masters|legends-z-?a|scarlet-violet|"
    r"pokopia|cafe-remix|trading-card-game)[a-z0-9-]*/"
)
_OTHER_GAME_TITLES = re.compile(
    r"^(pok[eé]mon (tcg|sleep|unite|champions|masters|pocket)\b|pok[eé]mon news this week)",
    re.IGNORECASE,
)
_TRAILER = re.compile(r"<p>\s*The post .*?appeared first on .*?</p>", re.DOTALL)
_PARAGRAPH = re.compile(r"<p\b[^>]*>(.*?)</p>", re.DOTALL)
_INLINE_TAG = re.compile(r"</?(a|abbr|b|em|i|span|strong|sup|sub|u)\b[^>]*>")


def _summary(entry) -> str:
    """The article's opening words.

    The feed's own excerpt drops styled words such as Pokemon types ("is a and
    type"), so the first real paragraphs are preferred when the feed carries them.
    """
    opening = ""
    for paragraph in _PARAGRAPH.findall(_TRAILER.sub("", entry.get("content", ""))):
        text = clean_text(_INLINE_TAG.sub("", paragraph))
        if len(text) >= 40:
            opening = f"{opening} {text}".strip()
        if len(opening) >= SUMMARY_LIMIT:
            break
    if opening:
        return opening
    excerpt = _TRAILER.sub("", entry["summary"])
    return excerpt.replace("[&#8230;]", "…").replace("[…]", "…")


def parse(data: bytes, oldest=None) -> list:
    items = []
    for entry in feeds.parse(data):
        title, link = entry["title"].strip(), entry["link"]
        if not title or not link:
            continue
        if _OTHER_GAME_SECTIONS.search(link) or _OTHER_GAME_TITLES.search(title):
            continue
        if oldest and entry["published"] and entry["published"] < oldest:
            continue
        try:
            items.append(make_item(
                source="gohub",
                key=link,
                title=title,
                url=link,
                label=tagging.community_label(title, entry["tags"]),
                topic=tagging.topic_for(title, tags=entry["tags"], default=POKEMON),
                published=entry["published"],
                summary=_summary(entry),
            ))
        except ValueError:
            continue  # an entry with an unusable title or link
    return items


def fetch(context) -> Result:
    oldest = context.now - timedelta(days=context.settings.get("max_age_days", MAX_AGE_DAYS))
    items, errors = {}, []
    for url in FEEDS:
        try:
            for item in parse(context.fetcher.get(url), oldest):
                items.setdefault(item["id"], item)
        except (OSError, ValueError, SourceError) as exc:
            errors.append(f"{url}: {exc}")
    if errors:
        # One dead feed must not hide the other, but it has to be visible.
        if not items:
            raise SourceError("; ".join(errors))
        print("warning: GO Hub feed failed: " + one_line("; ".join(errors)))
    return Result(list(items.values()))
