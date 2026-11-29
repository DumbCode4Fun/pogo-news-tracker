"""Past datamines and leaks, researched by hand: data/datamines.json.

Every finding names at least one source that was opened when it was written,
carries the date it was first reported (not the day it was added), and says
whether it has since been released. They are added to the page when it is built
and never stored in the news list, so they cannot show up as new or set off
alerts.
"""

import json
import re
from datetime import date

from . import model as m

FILE = "datamines.json"
STATUSES = ("unannounced", "teased", "announced", "live")
KINDS = (m.DATAMINE, m.LEAK, m.RUMOR)
NOTE_LIMIT = 220
# Sites the findings may link to. Add one only after opening and judging it.
HOSTS = (
    "pokemongohub.net", "pokemongo.com", "pokemongolive.com", "dexerto.com", "player.one",
    "gamerant.com", "maketecheasier.com", "outputlag.com", "gaminghq.eu", "pokemonblog.com",
    "screenrant.com", "play.google.com",
)
_DATE = re.compile(r"\d{4}-\d\d-\d\d")


class FindingError(ValueError):
    pass


def _day(text, what):
    if not isinstance(text, str) or not _DATE.fullmatch(text):
        raise FindingError(f"{what} is not a date")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise FindingError(f"{what} is not a date") from exc


def _link(entry, checked, what, titled=False):
    if not m.safe_url(entry.get("url"), HOSTS):
        raise FindingError(f"{what}: link is missing or from an unlisted site")
    name = m.clean_text(entry.get("name", ""))
    if not name:
        raise FindingError(f"{what}: source has no name")
    day = _day(entry.get("date"), f"{what}: source date")
    if day > checked:
        raise FindingError(f"{what}: source is dated after the check")
    found = {"name": name, "date": entry["date"], "url": entry["url"]}
    if titled:
        found["title"] = m.clean_text(entry.get("title", ""))
        if not found["title"]:
            raise FindingError(f"{what}: follow-up has no title")
    return found


def item_of(entry, checked) -> dict:
    ident = str(entry.get("id", ""))
    if not re.fullmatch(r"[a-z0-9-]{3,60}", ident):
        raise FindingError(f"bad id: {ident!r}")
    for field, limit in (("feature", 60), ("title", m.TITLE_LIMIT),
                         ("summary", m.SUMMARY_LIMIT), ("note", NOTE_LIMIT)):
        text = entry.get(field)
        if not isinstance(text, str) or not text.strip() or len(text) > limit:
            raise FindingError(f"{ident}: {field} is missing or longer than {limit}")
    if len(entry.get("app", "")) > NOTE_LIMIT:
        raise FindingError(f"{ident}: app note is too long")
    if entry.get("kind") not in KINDS or entry.get("status") not in STATUSES:
        raise FindingError(f"{ident}: unknown kind or status")
    day = _day(entry.get("date"), ident)
    sources = [_link(s, checked, ident) for s in entry.get("sources") or []]
    if not sources:
        raise FindingError(f"{ident}: no source")
    if day > min(date.fromisoformat(s["date"]) for s in sources):
        raise FindingError(f"{ident}: dated after its first source")
    followups = [_link(f, checked, ident, titled=True) for f in entry.get("followups") or []]
    if entry["status"] != "unannounced" and not followups:
        raise FindingError(f"{ident}: a status of {entry['status']} needs a follow-up link")

    when = f"{entry['date']}T12:00:00Z"
    item = m.make_item("findings", ident, entry["title"], sources[0]["url"], entry["kind"],
                       entry.get("topic"), summary=entry["summary"])
    # An empty first_seen is never newer than anyone's last visit.
    item.update(published=when, date=when, first_seen="", finding={
        "feature": m.clean_text(entry["feature"]), "status": entry["status"],
        "note": m.clean_text(entry["note"]), "app": m.clean_text(entry.get("app", "")),
        "sources": sources, "followups": followups})
    return item


def load(data_dir) -> dict:
    """{"checked": date text, "items": [...]}. One bad entry rejects the file."""
    path = data_dir / FILE
    if not path.exists():
        return {"checked": None, "items": []}
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
        checked = _day(content["checked"], "checked")
        items = [item_of(entry, checked) for entry in content["findings"]]
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
        raise FindingError(f"{FILE} cannot be read ({type(exc).__name__})") from exc
    if len({i["id"] for i in items}) != len(items):
        raise FindingError("two findings share an id")
    return {"checked": content["checked"], "items": items}
