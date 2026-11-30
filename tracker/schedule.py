"""The calendar as shown: the feed's entries, checked against event pages.

Applied when the page is built; the saved news list is never changed.

- An entry without a date takes it from its event page.
- An official page that gives other dates for an event of the same name wins.
- Raid bosses listed on an official event page get their own entries unless the
  feed already has them.
- A feed raid entry that such a list leaves out is marked as conflicting.
- Hand-checked corrections (data/corrections.json) name their sources and drop
  out by themselves when the feed changes.
- Past events (data/past_events.json) are added so earlier months are not empty.

Nothing added here counts as new or sets off alerts.
"""

import json
import re
from datetime import datetime, timedelta

from . import findings
from . import model as m
from .sources import eventpages
from .sources.scrapedduck import TOPIC_BY_TYPE
from .tagging import official_label, topic_for

PAST_FILE = "past_events.json"
CORRECTIONS_FILE = "corrections.json"
CORRECTION_HOSTS = findings.HOSTS + ("theclick.gg", "doctorpokegogo.com", "leekduck.com")

TIERS = {"mega": "Mega Raids", "five": "5-star Raid Battles", "shadow": "Shadow Raids"}
_FEED_TIER = {"mega": re.compile(r"\bin mega raids\b", re.I),
              "five": re.compile(r"\b5-star raid battles\b", re.I),
              "shadow": re.compile(r"\bin shadow raids\b", re.I)}
RAID_TYPES = ("raid-battles", "raid-day", "raid-weekend")
# Shorter official events (a three-hour raid day) add bosses, they replace none.
LONG_ENOUGH = timedelta(hours=48)
OVERLAP = timedelta(hours=24)
_FILLER = frozenset("mega primal shadow forme formes form wearing a an the and".split())
# Words too common to tie a page's date block to the page itself.
_COMMON = frozenset("pokemon pokémon go the and a of in event events day days".split())


class ScheduleError(ValueError):
    pass


def _when(text):
    try:
        return datetime.fromisoformat(str(text).rstrip("Z")[:16])
    except ValueError:
        return None


def _span(event):
    start = _when(event.get("start"))
    end = _when(event.get("end"))
    return (start, end) if start and end else None


def _show(text):
    when = _when(text)
    if not when:
        return "an unknown time"
    zone = " UTC" if str(text).endswith("Z") else ""
    return f"{when.day} {when:%b %H:%M}{zone}"


def _words(text):
    return set(re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", str(text).casefold()))


def _name_key(title):
    """A name without years, punctuation or the word "event" at its end."""
    words = [w for w in re.findall(r"[^\W_]+", str(title).casefold())
             if not re.fullmatch(r"20\d\d", w)]
    if words and words[-1] == "event":
        words.pop()
    return " ".join(words)


def _listed(boss, text_words):
    core = _words(boss) - _FILLER
    return bool(core) and core <= text_words


def _name_list(names):
    if len(names) > 4:
        names = [*names[:3], f"{len(names) - 3} more"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _own_window(url, name):
    """Whether the page's first date block is the page's own event.

    Some posts open with the dates of another event; their raid lists must not be
    given those dates. The address names the page's subject.
    """
    def distinctive(text):
        return {w for w in re.findall(r"[^\W\d_]+", text.casefold()) if w not in _COMMON}

    return bool(distinctive(name) & distinctive(url.rsplit("/", 1)[-1]))


def _note(item, kind, text, *links):
    item.setdefault("notes", []).append(
        {"kind": kind, "text": text,
         "links": [{"name": n, "url": u} for n, u in links]})


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        raise ScheduleError(f"{path.name} cannot be read ({type(exc).__name__})") from exc


def load_pages(data_dir) -> dict:
    try:
        return eventpages.load(data_dir / eventpages.FILE)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ScheduleError(f"{eventpages.FILE} cannot be read ({type(exc).__name__})") from exc


def load_past(data_dir) -> dict:
    """{"since", "checked", "items": [...], "pages": {url: details}}."""
    content = _read_json(data_dir / PAST_FILE)
    if content is None:
        return {"since": None, "checked": None, "items": [], "pages": {}}
    try:
        items = []
        for event in content["events"]:
            start = _when(event["start"])
            if not start or not _when(event["end"]):
                raise ScheduleError(f"past event without dates: {event.get('id')!r:.80}")
            kind = event["type"]
            item = m.make_item(
                "scrapedduck", event["id"], event["title"], event["url"], m.OFFICIAL,
                TOPIC_BY_TYPE.get(kind) or topic_for(event["title"]),
                event={"start": event["start"], "end": event["end"], "type": kind})
            item.update(date=f"{start:%Y-%m-%dT%H:%M:%S}Z", first_seen="", past=True)
            items.append(item)
        for post in content["posts"]:
            when = m.parse_iso_utc(post["date"])
            slug = post["url"].removeprefix("https://pokemongo.com")
            item = m.make_item(
                "official", slug, post["title"], post["url"],
                official_label(post["title"]), topic_for(post["title"]), published=when)
            item.update(date=item["published"], first_seen="", past=True)
            items.append(item)
        return {"since": content["since"], "checked": content["checked"], "items": items,
                "pages": dict(content["pages"])}
    except (KeyError, TypeError, AttributeError) as exc:
        raise ScheduleError(f"{PAST_FILE} is not in the expected shape") from exc
    except ValueError as exc:
        raise ScheduleError(f"{PAST_FILE}: {exc}") from exc


def load_corrections(data_dir) -> list:
    content = _read_json(data_dir / CORRECTIONS_FILE)
    if content is None:
        return []
    try:
        out = []
        for entry in content["corrections"]:
            sources = entry["sources"]
            if not sources or not all(m.safe_url(s["url"], CORRECTION_HOSTS) for s in sources):
                raise ScheduleError("a correction needs sources on listed sites")
            if not _when(entry["was_start"]) or not m.EVENT_TIME.fullmatch(entry["start"]):
                raise ScheduleError("a correction needs the old and the new start time")
            note = m.clean_text(entry["note"])
            if not note or len(note) > 400 or not m.safe_url(entry["url"], ("leekduck.com",)):
                raise ScheduleError("a correction needs a note and the calendar address")
            out.append({"url": entry["url"], "was_start": entry["was_start"],
                        "start": entry["start"], "note": note, "sources": sources})
        return out
    except (KeyError, TypeError, AttributeError) as exc:
        raise ScheduleError(f"{CORRECTIONS_FILE} is not in the expected shape") from exc


def _fill_dates(item, pages, windows):
    event = item["event"]
    if event.get("start"):
        return
    page = pages["leekduck"].get(item["url"]) or {}
    if page.get("start"):
        item["event"] = dict(event, start=page["start"], end=page.get("end"))
        _note(item, "dates", "The calendar feed gives no date; this one is from the event's "
              "Leek Duck page.", ("Leek Duck", item["url"]))
        return
    for url, details in windows.items():
        window = details["window"]
        if _name_key(window["name"]) == _name_key(item["title"]):
            item["event"] = dict(event, start=window["start"], end=window["end"])
            _note(item, "dates", "The calendar feed gives no date; this one is from the "
                  "official event page.", ("Official page", url))
            return


def _official_dates(item, windows):
    event = item["event"]
    if str(event.get("start") or "").endswith("Z") or not _span(event):
        return
    start, end = _span(event)
    for url, details in windows.items():
        window = details["window"]
        if _name_key(window["name"]) != _name_key(item["title"]):
            continue
        official = _span(window)
        # Far apart means another edition of a recurring event, not a disagreement.
        if not official or abs(official[0] - start) > timedelta(days=14):
            continue
        if official == (start, end):
            return
        _note(item, "conflict",
              f"Dates from the official page. The calendar feed says {_show(event['start'])} "
              f"to {_show(event['end'])}.", ("Official page", url))
        item["event"] = dict(event, start=window["start"], end=window["end"])
        return


def _overlap(a, b):
    return min(a[1], b[1]) - max(a[0], b[0])


def _raids(calendar, windows, posts):
    """Mark contradicted feed entries; return entries for bosses the feed lacks."""
    raids = [i for i in calendar if i["event"]["type"] in RAID_TYPES and _span(i["event"])]
    added = {}
    for url, details in sorted(windows.items()):
        window = details["window"]
        span = _span(window)
        if not span or span[1] - span[0] < LONG_ENOUGH or not _own_window(url, window["name"]):
            continue
        for group in details.get("raids", []):
            tier = group["tier"]
            # Bosses with their own dates (a footnote, a single day) cannot be placed.
            if tier not in TIERS or group["own_dates"]:
                continue
            bosses = group["bosses"]
            covered = False
            for item in raids:
                if _overlap(_span(item["event"]), span) < OVERLAP:
                    continue
                text = _words(f"{item['title']} {item.get('summary', '')}")
                if all(_listed(b, text) for b in bosses):
                    covered = True
                if _FEED_TIER[tier].search(item["title"]) and not any(
                        _listed(b, text) for b in bosses):
                    _note(item, "conflict",
                          f"The official {window['name']} page lists {TIERS[tier]} from "
                          f"{_show(window['start'])} to {_show(window['end'])} as "
                          f"{_name_list(bosses)}. It does not mention this entry's boss.",
                          ("Official page", url))
            key = (tier, window["start"], window["end"], tuple(sorted(bosses)))
            if covered or key in added:
                continue
            try:
                item = m.make_item(
                    "official", f"raids|{url}|{tier}",
                    f"{_name_list(bosses)} in {TIERS[tier]}", url, m.OFFICIAL, m.RAIDS,
                    summary=f"Bosses: {', '.join(bosses)}",
                    event={"start": window["start"], "end": window["end"],
                           "type": "raid-battles"})
            except ValueError:
                continue
            item.update(date=f"{window['start'][:16]}:00Z", first_seen="", derived=True,
                        post=posts.get(url))
            _note(item, "official", f"Listed on the official {window['name']} page.",
                  ("Official page", url))
            added[key] = item
    return list(added.values())


def _correct(item, corrections):
    for entry in corrections:
        start = item["event"].get("start")
        if item["url"] == entry["url"] and start and _when(start) == _when(entry["was_start"]):
            item["event"] = dict(item["event"], start=entry["start"])
            _note(item, "reported",
                  f"{entry['note']} The feed still says {_show(entry['was_start'])}.",
                  *[(s["name"], s["url"]) for s in entry["sources"]])


def apply(items, pages=None, past=None, corrections=()) -> list:
    """The news list as the page shows it."""
    pages = pages or {"official": {}, "leekduck": {}}
    past = past or {"items": [], "pages": {}}
    known = {i["url"] for i in items}
    out = [dict(i) for i in items]
    out += [dict(i) for i in past["items"] if i["url"] not in known]

    windows = {url: details for url, details in {**past["pages"], **pages["official"]}.items()
               if details.get("window") and m.safe_url(url, ("pokemongo.com",))}
    calendar = [i for i in out if i["source"] == "scrapedduck" and i.get("event")]
    for item in calendar:
        _fill_dates(item, pages, windows)
        _official_dates(item, windows)
    posts = {i["url"]: i["id"] for i in out if i["source"] == "official"}
    derived = _raids(calendar, windows, posts)
    # Last, so that conflicts are judged on what the feed said.
    for item in calendar:
        _correct(item, corrections)
    return out + derived
