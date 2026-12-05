"""One module per source.

Each module exposes NAME (shown on the site) and
fetch(context) -> Result(items, save). `save`, when set, persists source state
and is called only after the items were merged and stored.
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping, Optional


class SourceError(Exception):
    """The source answered but not in a shape we understand."""


@dataclass
class Context:
    fetcher: object
    now: datetime
    data_dir: Path
    settings: dict
    env: Mapping = field(default_factory=dict)
    store: Mapping = field(default_factory=dict)  # the news merged so far


@dataclass
class Result:
    items: list
    save: Optional[Callable[[], None]] = None


from . import (appcompare, assets, eventpages, eventsites, gamemaster, gohub,  # noqa: E402
               official, reddit, scrapedduck, youtube)

REGISTRY = {
    "official": official,
    "eventsites": eventsites,
    "scrapedduck": scrapedduck,
    "gohub": gohub,
    "reddit": reddit,
    "gamemaster": gamemaster,
    "assets": assets,
    "youtube": youtube,
    "appcompare": appcompare,
    # Last: it reads the pages of what the others found.
    "eventpages": eventpages,
}
