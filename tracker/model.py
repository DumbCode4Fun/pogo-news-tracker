"""The shared item shape, the fixed label/topic lists and small text helpers."""

import hashlib
import html
import re
import unicodedata
import urllib.parse
from datetime import datetime, timezone

OFFICIAL = "Official"
TEASE = "Official tease"
DATAMINE = "Datamine"
LEAK = "Leak"
RUMOR = "Rumor"
GUIDE = "Guide"
# Guide: advice, analysis or a write-up. It makes no unconfirmed claim of its own.
LABELS = [OFFICIAL, TEASE, DATAMINE, LEAK, RUMOR, GUIDE]

POKEMON = "Pokémon"
EVENTS = "Events"
RAIDS = "Raids"
FEATURES = "Features"
ITEMS = "Items"
SHOP = "Shop"
TOPICS = [POKEMON, EVENTS, RAIDS, FEATURES, ITEMS, SHOP]

SUMMARY_LIMIT = 280
TITLE_LIMIT = 200

# Where each source's links may lead. A source that starts pointing somewhere
# else has been tampered with or has changed; either way the item is refused.
LINK_HOSTS = {
    "official": ("pokemongo.com",),
    "eventsites": ("pokemongo.com",),
    "scrapedduck": ("leekduck.com",),
    "gohub": ("pokemongohub.net",),
    "reddit": ("reddit.com",),
    "gamemaster": ("github.com",),
    "assets": ("github.com",),
    "youtube": ("youtube.com",),
    "appcompare": ("play.google.com",),
    # Researched findings check their own, longer list of sites (findings.HOSTS).
    "findings": None,
}

EVENT_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d{1,6})?)?Z?")
EVENT_TYPE = re.compile(r"[a-z0-9-]{1,60}")


def iso_utc(moment: datetime) -> str:
    """Format an aware datetime as 2026-11-29T20:00:00Z."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_utc(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def clean_text(text: str) -> str:
    """Strip tags and entities and collapse whitespace."""
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = " ".join(unicodedata.normalize("NFC", text).split())
    # Drop invisible control characters, including those that reorder text. The
    # zero-width joiner stays because emoji are built with it.
    return "".join(c for c in text
                   if c == "‍" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co"))


def truncate(text: str, limit: int = SUMMARY_LIMIT) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return cut + "…"


def safe_url(url, hosts=None) -> bool:
    """An https address with a plain host, optionally limited to some domains."""
    if not isinstance(url, str) or len(url) > 600:
        return False
    # Printable ASCII only, without the characters that could break out of markup.
    if not re.fullmatch(r"https://[!#-;=?-\[\]_a-~]+", url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    host = parts.netloc.lower()
    if not re.fullmatch(r"[a-z0-9.-]+", host):  # no user name, port or odd characters
        return False
    return hosts is None or any(host == h or host.endswith("." + h) for h in hosts)


def safe_event(event) -> dict:
    """Keep only well-formed calendar fields."""
    def checked(value, rule):
        return value if isinstance(value, str) and rule.fullmatch(value) else None

    return {"start": checked(event.get("start"), EVENT_TIME),
            "end": checked(event.get("end"), EVENT_TIME),
            "type": checked(event.get("type"), EVENT_TYPE) or "event"}


def one_line(text, limit: int = 300) -> str:
    """Make a message safe to print in a build log.

    Error messages can quote downloaded content. GitHub reads lines starting with
    "::" as commands, so the text must stay on one line and lose that marker.
    """
    printable = "".join(c if c.isprintable() else " " for c in str(text))
    return " ".join(printable.replace("::", ":").split())[:limit]


def make_item(source, key, title, url, label, topic, published=None, summary="", event=None):
    """Build one item. `key` must be stable across runs for the same piece of news.

    published: aware datetime or None when the source gives no publication date.
    event: {"start": str|None, "end": str|None, "type": str} for calendar entries.
    """
    if label not in LABELS:
        raise ValueError(f"unknown label: {label}")
    if topic not in TOPICS:
        raise ValueError(f"unknown topic: {topic}")
    title = truncate(clean_text(title), TITLE_LIMIT)
    if not title:
        raise ValueError("item without a title")
    if not safe_url(url, LINK_HOSTS.get(source)):
        raise ValueError(f"item without a usable link: {url!r:.120}")
    item = {
        "id": hashlib.sha1(f"{source}|{key}".encode("utf-8", "replace")).hexdigest()[:16],
        "source": source,
        "title": title,
        "url": url,
        "summary": truncate(clean_text(summary)),
        "label": label,
        "topic": topic,
        "published": iso_utc(published) if published else None,
    }
    if event:
        item["event"] = safe_event(event)
    return item
