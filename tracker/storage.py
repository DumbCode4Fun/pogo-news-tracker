"""The saved item list and safe file writing."""

import json
import os
import tempfile
from pathlib import Path

from .duplicates import fold, folded_ids
from .model import LABELS, iso_utc, parse_iso_utc
from .tagging import community_label

# Fields a source may legitimately change after an item was first seen.
UPDATABLE = ("title", "url", "summary", "label", "topic", "event")


def write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def load_items(path: Path) -> dict:
    """Return the store; a damaged file raises instead of being overwritten."""
    if not path.exists():
        return {"version": 1, "updated": None, "items": []}
    store = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(store.get("items"), list):
        raise ValueError(f"{path} does not look like an item list")
    relabel(store)
    return store


def relabel(store: dict) -> None:
    """Give items saved with a retired label one of today's, judged from the title."""
    for item in store["items"]:
        if item.get("label") not in LABELS:
            item["label"] = community_label(item.get("title", ""))


def save_items(path: Path, store: dict) -> None:
    write_text_atomic(path, json.dumps(store, ensure_ascii=False, indent=1) + "\n")


def _event_start(item):
    """Calendar times have no zone unless they end in Z; the date is what matters."""
    start = (item.get("event") or {}).get("start")
    if not start:
        return None
    try:
        return parse_iso_utc(start[:19] + "Z")
    except ValueError:
        return None


def _timeline_date(item, now):
    """Where the item sits on the timeline.

    The publication date when there is one. A calendar entry has none: it counts
    as news on the day it first appeared, except that an event which had already
    started by then is filed under its start.
    """
    if item.get("published"):
        return min(item["published"], iso_utc(now))
    start = _event_start(item)
    if start and start < now:
        return iso_utc(start)
    return iso_utc(now)


def merge(store: dict, incoming: list, now) -> list:
    """Add new items to the store, refresh known ones. Returns the new ones.

    Nothing is ever removed: sources drop old entries, the saved list keeps them.
    """
    known = {item["id"]: item for item in store["items"]}
    folded = folded_ids(known.values())
    added = []
    for item in incoming:
        if item["id"] in folded:
            continue  # already listed as another link of a kept entry
        old = known.get(item["id"])
        if old is None:
            new = dict(item, first_seen=iso_utc(now), date=_timeline_date(item, now))
            known[new["id"]] = new
            added.append(new)
            continue
        for field in UPDATABLE:
            if field not in item:
                continue
            if field == "event" and old.get("event"):
                # The feed sometimes loses a date; the one already known stays.
                kept = {k: v for k, v in old["event"].items() if v}
                old[field] = dict(kept, **{k: v for k, v in item[field].items() if v})
                for k in ("start", "end"):
                    old[field].setdefault(k, None)
                continue
            old[field] = item[field]
        if item.get("published") and not old.get("published"):
            old["published"] = item["published"]
            old["date"] = _timeline_date(old, now)
    kept = fold(list(known.values()))
    store["items"] = sorted(kept, key=lambda i: (i["date"], i["id"]), reverse=True)
    store["updated"] = iso_utc(now)
    remaining = {item["id"] for item in kept}
    return [item for item in added if item["id"] in remaining]
