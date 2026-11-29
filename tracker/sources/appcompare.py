"""Entries from our own app comparison.

The comparison runs on the owner's computer (python -m tracker app) because
GitHub cannot reach a phone. It leaves its findings in data/app_items.json, and
this source adds them to the news list.
"""

import json

from .. import model as m
from ..appcompare import STORE_PAGE
from . import Result, SourceError

NAME = "Our app comparison"
ENTRIES_FILE = "app_items.json"


def fetch(context) -> Result:
    path = context.data_dir / ENTRIES_FILE
    if not path.exists():
        return Result([])
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
        return Result([
            m.make_item(source="appcompare", key=e["key"], title=e["title"], url=STORE_PAGE,
                        label=m.DATAMINE, topic=e["topic"], summary=e["summary"],
                        published=m.parse_iso_utc(e["published"]))
            for e in entries])
    except (ValueError, KeyError, TypeError) as exc:
        raise SourceError(f"{ENTRIES_FILE} cannot be read ({type(exc).__name__})") from exc
