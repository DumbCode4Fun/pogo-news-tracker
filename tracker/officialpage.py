"""Read an official event page: when the event runs and which raid bosses it lists.

Only whole paragraphs that are nothing but a date range in local time count as
the event's window; the first one on the page is the event's own. A weekday that
does not fit the date rejects the paragraph rather than guessing.
"""

import re
from datetime import date, datetime, timedelta
from html.parser import HTMLParser

from .model import TITLE_LIMIT, clean_text, truncate

MONTHS = ("january february march april may june july august september october november "
          "december").split()
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()

_MONTH = rf"({'|'.join(MONTHS)})"
_WEEKDAY = rf"(?:({'|'.join(WEEKDAYS)}),? )?"
_DAY = rf"{_WEEKDAY}{_MONTH} (\d{{1,2}})(?:, (20\d\d))?,?"
_TIME = r"(\d{1,2}):(\d\d) ([ap])\.?m\.?"
_END = r",? local time\.?"
_RANGE = re.compile(
    rf"(?:from )?{_DAY} (?:at )?{_TIME},? (?:to|until|through) {_DAY} (?:at )?{_TIME}{_END}", re.I)
_ONE_DAY = re.compile(rf"{_DAY} from {_TIME} to {_TIME}{_END}", re.I)
_TWO_DAYS = re.compile(
    rf"{_DAY} and {_WEEKDAY}(?:{_MONTH} )?(\d{{1,2}}), (20\d\d), from {_TIME} to {_TIME}{_END}", re.I)

_TIER = re.compile(
    r"(?:(?P<star>one|two|three|four|five|six)-star (?P<shadow>shadow )?raids"
    r"|(?P<named>mega|shadow|super mega|primal) raids)"
    r"(?P<rest>.*)", re.I)
_DATED = re.compile(rf"{_MONTH} \d", re.I)  # a date among the bosses
_BOSS_MARKS = "*^†‡ "
MAX_BOSSES = 40


class _Blocks(HTMLParser):
    """Headings and paragraphs in reading order; <br> splits a paragraph."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self._open = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("h1", "h2", "h3", "p"):
            self._open = {"tag": tag, "lines": [""], "bold": False}
        elif self._open is None:
            return
        elif tag == "br":
            self._open["lines"].append("")
        elif tag == "strong" and not "".join(self._open["lines"]).strip():
            self._open["bold"] = True

    def handle_startendtag(self, tag, attrs):
        if tag == "br" and self._open is not None:
            self._open["lines"].append("")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif self._open is not None and tag == self._open["tag"]:
            self._open["lines"] = [t for t in (clean_text(x) for x in self._open["lines"]) if t]
            if self._open["lines"]:
                self.blocks.append(self._open)
            self._open = None

    def handle_data(self, data):
        if self._open is not None and not self._skip:
            self._open["lines"][-1] += data


def _moment(weekday, month, day, year, hour, minute, half):
    when = datetime(int(year), MONTHS.index(month.lower()) + 1, int(day),
                    int(hour) % 12 + (12 if half.lower() == "p" else 0), int(minute))
    if weekday and WEEKDAYS[when.weekday()] != weekday.lower():
        raise ValueError("weekday does not fit the date")
    return when


def _year_for(month, day, published):
    """The year of a date written without one, near the day the page was published."""
    base = published or date.today()
    when = date(base.year, MONTHS.index(month.lower()) + 1, int(day))
    return base.year + 1 if when < base - timedelta(days=60) else base.year


def read_window(text, published=None):
    """(start, end) as local datetimes, or None if the text is not a date range."""
    try:
        found = _ONE_DAY.fullmatch(text)
        if found:
            weekday, month, day, year = found.group(1, 2, 3, 4)
            year = year or _year_for(month, day, published)
            start = _moment(weekday, month, day, year, *found.group(5, 6, 7))
            end = _moment(None, month, day, year, *found.group(8, 9, 10))
        elif (found := _TWO_DAYS.fullmatch(text)):
            weekday, month, day = found.group(1, 2, 3)
            weekday2, month2, day2, year = found.group(5, 6, 7, 8)
            start = _moment(weekday, month, day, year, *found.group(9, 10, 11))
            end = _moment(weekday2, month2 or month, day2, year, *found.group(12, 13, 14))
        elif (found := _RANGE.fullmatch(text)):
            weekday, month, day, year = found.group(1, 2, 3, 4)
            weekday2, month2, day2, year2 = found.group(8, 9, 10, 11)
            if not year2:
                year2 = _year_for(month2, day2, published)
            if not year:
                later = (MONTHS.index(month.lower()), int(day)) > (
                    MONTHS.index(month2.lower()), int(day2))
                year = int(year2) - 1 if later else year2
            start = _moment(weekday, month, day, year, *found.group(5, 6, 7))
            end = _moment(weekday2, month2, day2, year2, *found.group(12, 13, 14))
        else:
            return None
    except ValueError:
        return None
    return (start, end) if start < end else None


def _tier(line):
    found = _TIER.fullmatch(line)
    if not found:
        return None
    rest = found["rest"].strip()
    if found["shadow"] or (found["named"] or "").lower() == "shadow":
        key = "shadow"
    elif found["named"]:
        key = "mega" if found["named"].lower() == "mega" else "other"
    else:
        key = "five" if found["star"].lower() == "five" else "other"
    # A footnote mark or extra words mean these bosses follow other dates.
    return {"tier": key, "name": clean_text(line[:len(line) - len(found["rest"])]),
            "own_dates": bool(rest)}


def parse(page: str, published=None) -> dict:
    """{"window": {"name", "start", "end"} or None, "raids": [...]}."""
    reader = _Blocks()
    reader.feed(page)
    window, raids, heading = None, [], ""
    for block in reader.blocks:
        lines = block["lines"]
        if block["tag"] != "p":
            heading = " ".join(lines)
            continue
        if window is None and len(lines) == 1:
            span = read_window(lines[0], published)
            if span:
                window = {"name": truncate(heading, TITLE_LIMIT),
                          "start": span[0].strftime("%Y-%m-%dT%H:%M"),
                          "end": span[1].strftime("%Y-%m-%dT%H:%M")}
        if block["bold"] and len(lines) > 1 and "raid" in heading.lower():
            tier = _tier(lines[0])
            if tier:
                names = [x.strip(_BOSS_MARKS) for x in lines[1:]]
                dated = any(_DATED.search(x) for x in names)
                bosses = [b for b in names
                          if b and len(b) <= 60 and not _DATED.search(b)][:MAX_BOSSES]
                if bosses:
                    raids.append(dict(tier, bosses=bosses,
                                      own_dates=tier["own_dates"] or dated))
    return {"window": window, "raids": raids}
