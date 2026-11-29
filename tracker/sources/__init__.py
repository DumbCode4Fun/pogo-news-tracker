"""One module per source.

Each module exposes NAME (shown on the site) and
fetch(context) -> Result(items, save). `save`, when set, persists source state
and is called only after the items were merged and stored.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional


class SourceError(Exception):
    """The source answered but not in a shape we understand."""


@dataclass
class Context:
    fetcher: object
    now: datetime
    data_dir: Path
    settings: dict


@dataclass
class Result:
    items: list
    save: Optional[Callable[[], None]] = None


from . import gamemaster, gohub, official, reddit, scrapedduck  # noqa: E402

REGISTRY = {
    "official": official,
    "scrapedduck": scrapedduck,
    "gohub": gohub,
    "reddit": reddit,
    "gamemaster": gamemaster,
}
