"""Reading RSS and Atom feeds with the standard library."""

import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.parsers import expat

from .sources import SourceError

ATOM = "{http://www.w3.org/2005/Atom}"


def _refuse_doctype(*_):
    raise SourceError("feed contains a document type declaration")


def _root(data: bytes):
    try:
        # Feeds never need a document type; refusing one rules out entity tricks.
        # The XML parser itself looks for it, so padding or encoding cannot hide it.
        checker = expat.ParserCreate()
        checker.StartDoctypeDeclHandler = _refuse_doctype
        checker.EntityDeclHandler = _refuse_doctype
        checker.Parse(data, True)
        return ET.fromstring(data)
    except (ET.ParseError, expat.ExpatError) as exc:
        raise SourceError(f"feed is not valid XML: {exc}") from exc


def parse_date(text):
    if not text:
        return None
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            moment = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def parse(data: bytes) -> list:
    """Return entries as {title, link, published, summary, tags}."""
    root = _root(data)
    entries = []
    if root.tag == ATOM + "feed":
        for node in root.findall(ATOM + "entry"):
            link = next(
                (l.get("href") for l in node.findall(ATOM + "link")
                 if l.get("rel", "alternate") == "alternate"),
                None,
            )
            entries.append({
                "title": node.findtext(ATOM + "title") or "",
                "link": link,
                "published": parse_date(node.findtext(ATOM + "published")
                                        or node.findtext(ATOM + "updated")),
                "summary": node.findtext(ATOM + "summary")
                           or node.findtext(ATOM + "content") or "",
                "tags": [c.get("term", "") for c in node.findall(ATOM + "category")],
            })
    elif root.tag == "rss":
        for node in root.iter("item"):
            entries.append({
                "title": node.findtext("title") or "",
                "link": (node.findtext("link") or "").strip(),
                "published": parse_date(node.findtext("pubDate")),
                "summary": node.findtext("description") or "",
                "content": node.findtext(
                    "{http://purl.org/rss/1.0/modules/content/}encoded") or "",
                "tags": [c.text or "" for c in node.findall("category")],
            })
    else:
        raise SourceError(f"unknown feed type: {root.tag}")
    return entries
