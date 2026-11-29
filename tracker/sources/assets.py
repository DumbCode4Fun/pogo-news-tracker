"""New game images collected by PokeMiners (the pogo_assets repository).

Only GitHub's list of changed file names is read. No image is downloaded or
republished. The first run records where the history stands; entries appear for
images added after that.
"""

import json
import re

from .. import model as m
from ..storage import write_text_atomic
from ..tagging import topic_for
from . import Result, SourceError

NAME = "PokeMiners game images"
API = "https://api.github.com/repos/PokeMiners/pogo_assets/commits"
COMMIT_PAGE = "https://github.com/PokeMiners/pogo_assets/commit/"
STATE_FILE = "assets_state.json"
# GitHub allows 60 anonymous requests an hour, so a run stays well below that.
MAX_COMMITS = 15
MAX_NAMES = 12
SEEN_LIMIT = 200

_SHA = re.compile(r"[0-9a-f]{40}")
_DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_IMAGE = re.compile(r"Images/([A-Za-z0-9 _.&'()-]{1,80})/(?:.*/)?([A-Za-z0-9_.-]{1,120})\.png")
_POKEMON_FILE = re.compile(r"pm(\d{1,4})(?:\.[fc]([A-Z0-9_]+))?")


def _headers(context):
    token = context.env.get("GITHUB_TOKEN", "").strip()
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _get(context, url):
    try:
        return json.loads(context.fetcher.get(url, headers=_headers(context)).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceError(f"GitHub sent something other than JSON: {type(exc).__name__}") from exc


def species_names(data_dir) -> dict:
    """Pokedex number -> name, from the Game Master snapshot when there is one."""
    try:
        text = (data_dir / "gm_snapshot.json").read_text(encoding="utf-8")
    except OSError:
        return {}
    return {int(number): name.replace("_", " ").title() for number, name in
            re.findall(r'"V(\d{4})_POKEMON_([A-Z0-9_]+?)":\{', text)[::-1]}


def describe(paths, names) -> dict:
    """{group: [readable names]} for the added image files."""
    groups = {}
    for path in paths:
        found = _IMAGE.fullmatch(path)
        if not found:
            continue
        folder, stem = found.groups()
        pokemon = _POKEMON_FILE.match(stem)
        if folder.startswith("Pokemon") and pokemon:
            number, form = int(pokemon.group(1)), pokemon.group(2)
            label = names.get(number, f"#{number}")
            if form:
                label += f" ({form.replace('_', ' ').title()})"
            group = "Pokémon"
        elif folder.startswith("Pokemon"):
            group, label = "Pokémon", stem
        else:
            group, label = folder, stem
        entries = groups.setdefault(group, [])
        if label not in entries:
            entries.append(label)
    return groups


def _folder_name(folder) -> str:
    """"LocationCards" reads as "location card"."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", folder).lower().strip()
    return spaced[:-1] if spaced.endswith("s") else spaced


def _items(sha, moment, groups) -> list:
    items = []
    for group, entries in sorted(groups.items()):
        shown = ", ".join(entries[:MAX_NAMES])
        if len(entries) > MAX_NAMES:
            shown += f" and {len(entries) - MAX_NAMES} more"
        kind = group if group == "Pokémon" else _folder_name(group)
        count = f"{len(entries)} new {kind} image" + ("" if len(entries) == 1 else "s")
        items.append(m.make_item(
            source="assets", key=f"{sha}|{group}", title=f"{count} in the game files",
            url=COMMIT_PAGE + sha, label=m.DATAMINE,
            topic=m.POKEMON if group == "Pokémon" else topic_for(group, default=m.FEATURES),
            published=moment, summary=shown))
    return items


def fetch(context) -> Result:
    path = context.data_dir / STATE_FILE
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except json.JSONDecodeError as exc:
        raise SourceError(f"{STATE_FILE} is damaged") from exc

    listing = _get(context, f"{API}?per_page={MAX_COMMITS}")
    try:
        commits = [(c["sha"], c["commit"]["committer"]["date"], len(c["parents"]))
                   for c in listing]
    except (KeyError, TypeError) as exc:
        raise SourceError("commit list has changed shape") from exc
    if not commits or not all(_SHA.fullmatch(str(s)) and _DATE.fullmatch(str(d))
                              for s, d, _ in commits):
        raise SourceError("commit list has changed shape")

    # Remembering several commits, not just the newest: contributed commits can
    # arrive carrying older dates than ones already seen.
    seen = [str(sha) for sha in (state or {}).get("seen", [])]
    listed = [sha for sha, _, _ in commits]
    remembered = (listed + [sha for sha in seen if sha not in listed])[:SEEN_LIMIT]

    def save():
        write_text_atomic(path, json.dumps({"seen": remembered}) + "\n")

    if state is None:
        print("Game images: starting point recorded; images added from now on are reported")
        return Result([], save)
    new = [(sha, date, parents) for sha, date, parents in commits if sha not in seen]
    if not new:
        return Result([])
    if len(new) == len(commits):
        print("warning: more image updates than one run reads; older ones are skipped")
    # A merge repeats the files of the commits it brings in.
    fresh = [(sha, date) for sha, date, parents in new if parents < 2]

    items, names = [], species_names(context.data_dir)
    for sha, date in reversed(fresh):
        detail = _get(context, f"{API}/{sha}")
        try:
            added = [str(f["filename"]) for f in detail["files"] if f["status"] == "added"]
        except (KeyError, TypeError) as exc:
            raise SourceError("commit details have changed shape") from exc
        items.extend(_items(sha, m.parse_iso_utc(date), describe(added, names)))
    return Result(items, save)
