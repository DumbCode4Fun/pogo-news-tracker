"""Event calendar: Leek Duck data published by the ScrapedDuck project."""

import json

from .. import model as m
from ..tagging import topic_for
from . import Result, SourceError

NAME = "Leek Duck calendar"
URL = "https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/events.min.json"

TOPIC_BY_TYPE = {
    "raid-battles": m.RAIDS,
    "raid-day": m.RAIDS,
    "raid-hour": m.RAIDS,
    "raid-weekend": m.RAIDS,
    "max-battles": m.RAIDS,
    "max-mondays": m.RAIDS,
    "community-day": m.EVENTS,
    "event": m.EVENTS,
    "season": m.EVENTS,
    "pokemon-spotlight-hour": m.EVENTS,
    "pokemon-go-tour": m.EVENTS,
    "pokemon-go-fest": m.EVENTS,
    "research": m.EVENTS,
    "timed-research": m.EVENTS,
    "choose-your-path": m.EVENTS,
    "go-battle-league": m.FEATURES,
    "go-pass": m.SHOP,
}


def _names(entries, limit=8):
    names = [e.get("name") for e in entries or [] if isinstance(e, dict) and e.get("name")]
    text = ", ".join(names[:limit])
    return text + (f" and {len(names) - limit} more" if len(names) > limit else "")


def _summary(event):
    parts = [event.get("heading") or ""]
    extra = event.get("extraData") or {}
    raid = extra.get("raidbattles") or {}
    if raid.get("bosses"):
        parts.append("Bosses: " + _names(raid["bosses"]))
    spotlight = extra.get("spotlight") or {}
    if spotlight.get("name"):
        featured = _names(spotlight.get("list")) or spotlight["name"]
        parts.append("Featured: " + featured)
        if spotlight.get("bonus"):
            parts.append("Bonus: " + spotlight["bonus"])
    community = extra.get("communityday") or {}
    if community.get("spawns"):
        parts.append("Featured: " + _names(community["spawns"]))
    codes = extra.get("promocodes")
    if codes:
        parts.append("Promo codes: " + ", ".join(str(c) for c in codes[:5]))
    return " · ".join(p for p in parts if p)


def parse(text: str) -> list:
    try:
        events = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SourceError(f"calendar is not valid JSON: {exc}") from exc
    if not isinstance(events, list):
        raise SourceError("calendar is not a list; the format has probably changed")
    items, skipped = [], 0
    for event in events:
        try:
            kind = event.get("eventType") or "event"
            name = event["name"]
            items.append(m.make_item(
                source="scrapedduck",
                key=event["eventID"],
                title=name,
                url=event["link"],
                label=m.OFFICIAL,
                topic=TOPIC_BY_TYPE.get(kind) or topic_for(name),
                summary=_summary(event),
                # Times without a trailing Z are the player's local time.
                event={"start": event.get("start"), "end": event.get("end"), "type": kind},
            ))
        except (KeyError, TypeError, ValueError, AttributeError):
            skipped += 1
    if not items or skipped > len(items):
        raise SourceError(f"calendar format has probably changed ({skipped} unreadable entries)")
    return items


def fetch(context) -> Result:
    return Result(parse(context.fetcher.get_text(URL)))
