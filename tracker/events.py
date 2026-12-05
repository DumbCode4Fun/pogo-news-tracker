"""Which news is about which announced event.

Anchors are calendar entries, and official posts that have no calendar entry.
Official posts, official videos and guides attach to the anchor they are about,
so the page can show one event once with everything about it, and can tell a
guide to something confirmed from one that is not.

Datamines, leaks and rumors are never attached: mentioning an announced Pokemon
does not make a claim confirmed. (Linked chains still connect them.)
"""

import re
from datetime import date, timedelta

from . import model as m
from .chains import GENERIC, MONTHS, words

GROUPS = {
    "event": "Events", "community": "Community Day", "raids": "Raids", "max": "Max Battles",
    "spotlight": "Spotlight Hour", "pvp": "GO Battle League", "research": "Research",
    "season": "Seasons & passes", "tour": "Tours & festivals",
}
GROUP_OF = {
    "raid-battles": "raids", "raid-day": "raids", "raid-hour": "raids", "raid-weekend": "raids",
    "max-battles": "max", "max-mondays": "max", "community-day": "community",
    "pokemon-spotlight-hour": "spotlight", "go-battle-league": "pvp", "season": "season",
    "go-pass": "season", "pokemon-go-tour": "tour", "pokemon-go-fest": "tour",
    "wild-area": "tour", "city-safari": "tour",
    "research": "research", "timed-research": "research", "choose-your-path": "research",
}
# An article must use this word to be about an entry of this type: "December"
# alone does not make something about the December Community Day.
REQUIRED_WORD = {"community-day": "community", "pokemon-spotlight-hour": "spotlight",
                 "go-pass": "pass", "season": "season"}
# Between two entries about the same Pokemon, one of these types is preferred
# only when its word is used too.
PREFERRED_WORD = {"raid-hour": "hour", "raid-day": "day", "max-mondays": "monday"}
# Words that tie a lone Pokemon name to a battle or event of that name.
FORMAT_WORDS = frozenset("""
raid raids day hour mega max community spotlight monday battle battles shadow gigantamax
dynamax pass research season event
""".split())
# Words in an entry's name that say nothing about which one it is.
EXTRA_GENERIC = frozenset("star edition forme formes cup".split())
SPECIFIC_GENERIC = (GENERIC - MONTHS) | EXTRA_GENERIC

# A word used by more official posts than this does not say which story is meant.
RARE = 3
# Sources whose items are the developer's own words about an event.
OFFICIAL_SOURCES = ("official", "eventsites")
# Notes about an event, not the event's own story.
_NOTICE = re.compile(r"^notice\b|\bclarification\b|\badditional info", re.IGNORECASE)

BEFORE = timedelta(days=60)
# Tours, fests and the like are announced months ahead.
BIG_EVENTS = ("pokemon-go-tour", "pokemon-go-fest", "wild-area")
BIG_BEFORE = timedelta(days=150)
AFTER = timedelta(days=10)
UNDATED_WINDOW = timedelta(days=150)

_ROUNDUP = re.compile(
    r"\bthis week\b|\bevents, raids\b|\b(content|monthly) update\b|\broundup\b", re.IGNORECASE)


def _day(text):
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _name_words(title):
    return set(words(re.sub(r"\([^)]*\)", " ", title)))


def _about_words(item):
    """The words that say what an article is about; official addresses name the subject."""
    found = set(words(item["title"]))
    if item["source"] in OFFICIAL_SOURCES:
        found |= set(words(item["url"].rsplit("/", 1)[-1].replace("_", " ").replace("-", " ")))
    return found


def anchor_of(item) -> dict:
    event = item["event"]
    name = _name_words(item["title"])
    return {
        "id": item["id"], "title": item["title"], "type": event["type"],
        "group": GROUP_OF.get(event["type"], "event"), "start": event["start"],
        "end": event["end"], "url": item["url"], "official": [], "videos": [], "guides": [],
        "source": item["source"], "notes": item.get("notes", []),
        "_name": name, "_core": name - SPECIFIC_GENERIC, "_seen": item["first_seen"],
    }


def _in_time(item, anchor):
    when = _day(item["date"])
    start, end = _day(anchor["start"]), _day(anchor["end"])
    if when is None:
        return False
    if start is None:
        return abs(when - _day(anchor["_seen"])) <= UNDATED_WINDOW
    lead = BIG_BEFORE if anchor["type"] in BIG_EVENTS else BEFORE
    return start - lead <= when <= (end or start) + AFTER


def match_event(item, anchors):
    """The calendar entry this item is about, or None."""
    about = _about_words(item)
    best, best_score = None, None
    for anchor in anchors:
        core, kind = anchor["_core"], anchor["type"]
        if not core or not core <= about or not _in_time(item, anchor):
            continue
        required = REQUIRED_WORD.get(kind)
        if required and required not in about:
            continue
        # One Pokemon name could be anything; it needs the battle or event too.
        if len(core) == 1 and not about & anchor["_name"] & FORMAT_WORDS and not required:
            continue
        preferred = PREFERRED_WORD.get(kind)
        start = _day(anchor["start"])
        distance = abs((_day(item["date"]) - start).days) if start else 999
        score = (len(core), preferred is None or preferred in about,
                 len(about & anchor["_name"]) / len(anchor["_name"]), -distance)
        if best_score is None or score > best_score:
            best, best_score = anchor, score
    return best


def match_story(item, stories):
    """The official post without a calendar entry that this item is about.

    Two distinctive words must be shared, one of them rare among official posts:
    "Wild Area" alone fits a whole family of posts.
    """
    about = _about_words(item) - SPECIFIC_GENERIC
    spread = {}
    for story in stories:
        for word in story["_core"]:
            spread[word] = spread.get(word, 0) + 1
    best, best_score = None, None
    for story in stories:
        shared = about & story["_core"]
        gap = abs((_day(item["date"]) - _day(story["_seen"])).days)
        if len(shared) < 2 or gap > BEFORE.days or all(spread[w] > RARE for w in shared):
            continue
        score = (len(shared), -gap)
        if best_score is None or score > best_score:
            best, best_score = story, score
    return best


def covered_by(roundup, anchors):
    text = _about_words(roundup) | set(words(roundup["summary"]))
    return [a["id"] for a in anchors
            # A month name alone turns up in any dated text.
            if a["_core"] - MONTHS and a["_core"] <= text and _in_time(roundup, a)
            and (len(a["_core"]) > 1 or text & a["_name"] & FORMAT_WORDS)]


def build(items) -> dict:
    """{"events": [...], "stories": [...], "about": {item id: anchor id},
    "covers": {item id: [anchor ids]}}"""
    calendar = [i for i in items if i.get("event")]
    anchors = [anchor_of(i) for i in calendar]
    about, covers, stories = {}, {}, []

    def attach(item, anchor, role):
        anchor[role].append(item["id"])
        about[item["id"]] = anchor["id"]

    # An entry made from an official page already names its post.
    posts = {i["id"]: i["post"] for i in calendar if i.get("post")}
    for anchor in anchors:
        if anchor["id"] in posts:
            anchor["official"].append(posts[anchor["id"]])

    roles = {"official": "official", "eventsites": "official", "youtube": "videos"}
    official = sorted((i for i in items if i["source"] in OFFICIAL_SOURCES and not i.get("event")),
                      key=lambda i: i["date"])
    for item in official:
        if _ROUNDUP.search(item["title"]):
            continue
        anchor = match_event(item, anchors)
        if anchor:
            attach(item, anchor, "official")
        elif not _NOTICE.search(item["title"]):
            story = {"id": item["id"], "title": item["title"], "url": item["url"],
                     "official": [item["id"]], "videos": [], "guides": [],
                     "_core": _about_words(item) - SPECIFIC_GENERIC, "_seen": item["date"]}
            stories.append(story)

    for item in sorted(items, key=lambda i: i["date"]):
        guide = item["label"] == m.GUIDE and item["source"] not in OFFICIAL_SOURCES
        video = item["source"] == "youtube"
        if not (guide or video):
            continue
        if _ROUNDUP.search(item["title"]):
            found = covered_by(item, anchors)
            if found:
                covers[item["id"]] = found
            continue
        role = roles.get(item["source"], "guides")
        anchor = match_event(item, anchors) or match_story(item, stories)
        if anchor:
            attach(item, anchor, role)

    stories = [s for s in stories if s["videos"] or s["guides"]]
    for story in stories:
        about[story["id"]] = story["id"]

    def public(anchor):
        return {k: v for k, v in anchor.items() if not k.startswith("_")}

    return {"events": [public(a) for a in anchors], "stories": [public(s) for s in stories],
            "about": about, "covers": covers}
