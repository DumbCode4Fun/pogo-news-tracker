"""Read one Leek Duck event page: its name, kind and times.

The calendar feed is built from these pages, but it sometimes gives no date, and
it drops events once they are over.
"""

import re
import unicodedata
from datetime import date, datetime, timezone

from .model import EVENT_TYPE, clean_text

_TITLE = re.compile(r'<h1 class="page-title">(.*?)</h1>', re.S)
_TYPE = re.compile(r'<div class="page-tags">\s*<div class="tag ([^"\s]+)"')
_ROW = re.compile(r'<div class="schedule-row"([^>]*)>')
_ATTRIBUTE = re.compile(r'data-([a-z-]+)="([^"]*)"')


def _time(text):
    """Local times stay as written; times with an offset become UTC with a Z."""
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        return when.strftime("%Y-%m-%dT%H:%M")
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def _kind(text):
    """The page writes some kinds with accents ("pok\u00e9mon-spotlight-hour")."""
    plain = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode()
    return plain if EVENT_TYPE.fullmatch(plain) else "event"


def _runs(days):
    """Join days that follow each other; a gap of a whole day starts a new run."""
    runs = []
    for start, end in sorted(days):
        if runs and (date.fromisoformat(start[:10])
                     - date.fromisoformat(runs[-1][1][:10])).days <= 1:
            runs[-1][1] = max(runs[-1][1], end)
        else:
            runs.append([start, end])
    return [tuple(run) for run in runs]


def parse(page: str) -> dict:
    """{"title", "type", "start", "end", "spans"}; times are None when not given.

    "spans" lists the separate (start, end) runs of an event held on days that
    do not follow each other.
    """
    title = _TITLE.search(page)
    kind = _TYPE.search(page)
    starts, ends, days = [], [], []
    for row in _ROW.finditer(page):
        values = dict(_ATTRIBUTE.findall(row[1]))
        part = values.get("kind")
        try:
            if part in ("single", "day"):
                days.append((_time(values["start"]), _time(values["end"])))
            elif part == "start":
                starts.append(_time(values["start"]))
            elif part == "end":
                # An end row carries its time in data-start too.
                ends.append(_time(values.get("end") or values["start"]))
        except (KeyError, ValueError):
            continue
    spans = _runs(days)
    if starts and ends:
        spans = _runs([*spans, (min(starts), max(ends))])
    return {
        "title": clean_text(title[1]) if title else "",
        "type": _kind(kind[1]) if kind else "event",
        "start": spans[0][0] if spans else (min(starts) if starts else None),
        "end": spans[-1][1] if spans else (max(ends) if ends else None),
        "spans": spans,
    }
