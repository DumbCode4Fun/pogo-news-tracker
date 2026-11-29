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


@dataclass
class Result:
    items: list
    save: Optional[Callable[[], None]] = None


from . import (appcompare, assets, gamemaster, gohub, official, reddit,  # noqa: E402
               scrapedduck, youtube)

REGISTRY = {
    "official": official,
    "scrapedduck": scrapedduck,
    "gohub": gohub,
    "reddit": reddit,
    "gamemaster": gamemaster,
    "assets": assets,
    "youtube": youtube,
    "appcompare": appcompare,
}
