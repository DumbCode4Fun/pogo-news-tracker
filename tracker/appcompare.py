"""Our own app comparison: what is new in the installed game since the last version.

Works only on app files already on this computer or on a connected phone. It
never connects to the game, uses no account and runs nothing from the app: the
files are read as zip archives of data.

Compared: the English in-game text, and the names listed in the asset catalogue
(images, models and effects). No image is extracted.

What gets published is deliberately small: counts, new move and item names, and
a few short quotes, at most 280 characters per entry. The full text and the
baseline stay on this computer.
"""

import gzip
import hashlib
import io
import json
import re
import zipfile

from . import gmschema
from . import model as m
from .model import clean_text, iso_utc, truncate
from .storage import write_text_atomic

TEXT_FILE = "assets/text/i18n_en-us.jgz"
CATALOG_FILE = "assets/aa/catalog.json"
STORE_PAGE = "https://play.google.com/store/apps/details?id=com.nianticlabs.pokemongo"

MAX_ENTRY_BYTES = 80 * 1024 * 1024
MIN_STRINGS = 5_000
# Fewer than this share of the old strings means a broken read, not a new version.
MIN_SIZE_RATIO = 0.8
# How much of the game's own writing one version may put on the public page.
MAX_NAMED_ENTRIES = 10
MAX_TEXT_ENTRIES = 8
MAX_ASSET_ENTRIES = 5
MAX_QUOTES = 4
QUOTE_LENGTH = 80
KEEP_ENTRIES = 300

ASSET_TYPES = (".png", ".psd", ".jpg", ".tga", ".spriteatlas", ".spriteatlasv2", ".prefab", ".fbx")
_NAMED = (
    (re.compile(r"move_name_\d+"), "New move added: {}", m.FEATURES),
    (re.compile(r"item_(?!.*(desc|description)).*_name|item_name_\d+"), "New item added: {}",
     m.ITEMS),
    (re.compile(r"pokemon_name_\d+"), "New Pokémon data: {}", m.POKEMON),
)
# First part of a text's key -> what it is about.
_AREAS = {
    "raid": ("raids", m.RAIDS), "bread": ("Max Battles", m.RAIDS),
    "max": ("Max Battles", m.RAIDS), "quest": ("research tasks", m.EVENTS),
    "event": ("events", m.EVENTS), "season": ("seasons", m.EVENTS),
    "badge": ("medals", m.EVENTS), "city": ("city events", m.EVENTS),
    "pokemon": ("Pokémon", m.POKEMON), "form": ("Pokémon forms", m.POKEMON),
    "item": ("items", m.ITEMS), "avatar": ("avatar items", m.SHOP),
    "iap": ("the shop", m.SHOP), "shop": ("the shop", m.SHOP),
    "store": ("the shop", m.SHOP), "move": ("moves", m.FEATURES),
    "battle": ("battles", m.FEATURES), "combat": ("battles", m.FEATURES),
    "route": ("routes", m.FEATURES), "party": ("Party Play", m.FEATURES),
    "buddy": ("buddies", m.FEATURES), "settings": ("settings", m.FEATURES),
}


class AppError(ValueError):
    pass


def _entry(archive, name):
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_ENTRY_BYTES:
        raise AppError(f"{name} is unexpectedly large")
    with archive.open(info) as handle:
        data = handle.read(MAX_ENTRY_BYTES + 1)
    if len(data) > MAX_ENTRY_BYTES:
        raise AppError(f"{name} is unexpectedly large")
    return data


def read_text(raw: bytes) -> dict:
    """The game's text file: gzipped JSON holding [key, text, key, text, ...]."""
    try:
        data = gzip.GzipFile(fileobj=io.BytesIO(raw)).read(MAX_ENTRY_BYTES + 1)
        if len(data) > MAX_ENTRY_BYTES:
            raise AppError("the text file unpacks to an unexpected size")
        flat = gmschema.parse_json(data)["data"]
    except (OSError, EOFError, KeyError, TypeError, gmschema.SchemaError) as exc:
        raise AppError(f"the text file cannot be read ({type(exc).__name__})") from exc
    if (not isinstance(flat, list) or len(flat) % 2
            or not all(isinstance(value, str) for value in flat)):
        raise AppError("the text file is no longer a list of keys and texts")
    return dict(zip(flat[::2], flat[1::2]))


def read_assets(raw: bytes) -> list:
    try:
        names = gmschema.parse_json(raw)["m_InternalIds"]
    except (KeyError, TypeError, gmschema.SchemaError) as exc:
        raise AppError("the asset catalogue cannot be read") from exc
    return sorted({n for n in names if isinstance(n, str) and n.startswith("Assets/")
                   and n.lower().endswith(ASSET_TYPES) and len(n) <= 300})


def read_app(paths) -> dict:
    """{"text": {...}, "assets": [...]} from one or more APK files."""
    text, assets = None, []
    for path in paths:
        try:
            with zipfile.ZipFile(path) as archive:
                raw = _entry(archive, TEXT_FILE)
                if raw is not None:
                    text = read_text(raw)
                catalog = _entry(archive, CATALOG_FILE)
                if catalog is not None:
                    assets = read_assets(catalog)
        except zipfile.BadZipFile as exc:
            raise AppError(f"not an app file: {path}") from exc
    if text is None:
        raise AppError("no English text found in these files; the app's layout may have changed")
    if len(text) < MIN_STRINGS:
        raise AppError(f"only {len(text)} texts found; the file looks incomplete")
    return {"text": text, "assets": assets}


def _hash(value):
    return hashlib.sha1(value.encode("utf-8", "replace")).hexdigest()[:12]


def baseline_of(app, version) -> dict:
    return {"version": version, "text": {k: _hash(v) for k, v in app["text"].items()},
            "assets": app["assets"]}


def _quotes(values):
    """A few short, readable examples: sentences before single words."""
    readable = []
    for value in values:
        value = clean_text(value)
        if len(value) >= 4 and "://" not in value and value not in readable:
            readable.append(value)
    readable.sort(key=lambda v: (" " not in v, len(v) > QUOTE_LENGTH))
    return " · ".join(f"“{truncate(v, QUOTE_LENGTH)}”" for v in readable[:MAX_QUOTES])


def _largest(groups, limit):
    ordered = sorted(groups.items(), key=lambda g: (-len(g[1]), g[0]))
    return ordered[:limit], [value for _, values in ordered[limit:] for value in values]


def diff(old, app, version) -> list:
    """Entries as {"key", "title", "topic", "summary"} for what is new."""
    text, before = app["text"], old["text"]
    added = [k for k in text if k not in before]
    changed = [k for k in text if k in before and before[k] != _hash(text[k])]
    entries = []

    def add(key, title, topic, summary):
        entries.append({"key": f"{version['code']}|{key}", "title": title, "topic": topic,
                        "summary": truncate(summary)})

    label = f"app {version['name']}"
    areas, named = {}, 0
    for key in added:
        value = clean_text(text[key])
        match = next(((t, topic) for rule, t, topic in _NAMED if rule.fullmatch(key)), None)
        # Placeholders such as ">+" are not names.
        if (match and len(value) <= 60 and re.search(r"[^\W\d_]{3}", value)
                and named < MAX_NAMED_ENTRIES):
            named += 1
            add(key, match[0].format(value), match[1], f"New name in the text of {label}.")
            continue
        areas.setdefault(_AREAS.get(key.split("_")[0], ("other things", m.FEATURES)),
                         []).append(text[key])
    shown, rest = _largest(areas, MAX_TEXT_ENTRIES)
    for (area, topic), values in shown:
        count = f"{len(values)} new in-game text" + ("" if len(values) == 1 else "s")
        add(f"text|{area}", f"{count} about {area} ({label})", topic, _quotes(values))
    if rest:
        add("text|rest", f"{len(rest)} more new in-game texts ({label})", m.FEATURES,
            _quotes(rest))
    if changed:
        add("text|changed", f"{len(changed)} in-game texts reworded ({label})", m.FEATURES,
            _quotes(text[k] for k in changed))

    folders = {}
    for name in sorted(set(app["assets"]) - set(old["assets"])):
        parts = name.split("/")
        folder = parts[2] if len(parts) > 3 else parts[1]
        folders.setdefault(folder, []).append(parts[-1].rsplit(".", 1)[0])
    shown, rest = _largest(folders, MAX_ASSET_ENTRIES)
    for folder, names in shown:
        names = sorted(set(names))
        count = f"{len(names)} new app asset" + ("" if len(names) == 1 else "s")
        add(f"assets|{folder}", f"{count} in {clean_text(folder)} ({label})",
            _AREAS.get(folder.lower().rstrip("s"), ("", m.FEATURES))[1], ", ".join(names))
    if rest:
        add("assets|rest", f"{len(set(rest))} more new app assets ({label})", m.FEATURES,
            ", ".join(sorted(set(rest))))
    return entries


def compare(paths, version, baseline_path, entries_path, now) -> str:
    """Record a baseline, or add entries for what changed since it. Returns a report."""
    app = read_app(paths)
    old = None
    if baseline_path.exists():
        old = json.loads(baseline_path.read_text(encoding="utf-8"))
    record = json.dumps(baseline_of(app, version), ensure_ascii=False, separators=(",", ":"))
    if old is None:
        write_text_atomic(baseline_path, record)
        return (f"Baseline recorded for version {version['name']}: {len(app['text'])} texts, "
                f"{len(app['assets'])} asset names. Changes are reported from the next version.")
    if version["code"] == old["version"]["code"]:
        return f"Version {version['name']} is already the baseline; nothing to do."
    if version["code"] < old["version"]["code"]:
        raise AppError(f"version {version['name']} is older than the baseline "
                       f"{old['version']['name']}")
    if len(app["text"]) < len(old["text"]) * MIN_SIZE_RATIO:
        raise AppError("far fewer texts than before; not trusting this read")

    entries = diff(old, app, version)
    saved = []
    if entries_path.exists():
        saved = json.loads(entries_path.read_text(encoding="utf-8"))
    known = {e["key"] for e in saved}
    saved += [dict(e, published=iso_utc(now)) for e in entries if e["key"] not in known]
    # Entries first: the baseline must not move past changes that were not written.
    write_text_atomic(entries_path,
                      json.dumps(saved[-KEEP_ENTRIES:], ensure_ascii=False, indent=1) + "\n")
    write_text_atomic(baseline_path, record)
    return (f"Version {old['version']['name']} -> {version['name']}: {len(entries)} entries "
            f"written to {entries_path.name}.")
