"""Strict checks on a downloaded Game Master before anything reads it.

The file comes from a third party and later versions arrive without anyone
looking at them, so every rule here fails closed: one violation rejects the
whole file. These checks prove the file is plain data of the expected shape.
They cannot prove that its values are true.
"""

import json
import math
import re

TIMESTAMP_MAX_BYTES = 4 * 1024
FILE_MAX_BYTES = 40 * 1024 * 1024
MIN_TEMPLATES = 5_000
MAX_TEMPLATES = 100_000
MAX_DEPTH = 20
MAX_STRING = 4_000
MAX_KEY = 120
MAX_LIST = 20_000

TEMPLATE_ID = re.compile(r"[A-Za-z0-9_.\-]{1,200}")
IDENTIFIER = re.compile(r"[A-Za-z0-9_]{1,100}")


class SchemaError(ValueError):
    pass


def _reject_constant(text):
    raise SchemaError(f"not a JSON number: {text}")


def _no_duplicates(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise SchemaError("an object repeats a key")
    return result


def parse_json(raw: bytes):
    """Plain JSON only: valid UTF-8, no NaN or Infinity, no repeated keys."""
    try:
        return json.loads(raw.decode("utf-8"), parse_constant=_reject_constant,
                          object_pairs_hook=_no_duplicates)
    except RecursionError as exc:
        raise SchemaError("nested too deeply") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SchemaError(f"not valid UTF-8 JSON: {type(exc).__name__}") from exc


def parse_timestamp(raw: bytes) -> dict:
    stamp = parse_json(raw)
    if not isinstance(stamp, dict) or not set(stamp) <= {"batchId", "uploadTime"}:
        raise SchemaError("unexpected timestamp.json shape")
    for key, value in stamp.items():
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{10,16}", value):
            raise SchemaError(f"{key} is not a number of the expected length")
    if "batchId" not in stamp:
        raise SchemaError("timestamp.json has no batchId")
    return stamp


def _check_tree(value, depth):
    if depth > MAX_DEPTH:
        raise SchemaError("nested too deeply")
    if isinstance(value, dict):
        for key, child in value.items():
            if len(key) > MAX_KEY:
                raise SchemaError("over-long key")
            _check_tree(child, depth + 1)
    elif isinstance(value, list):
        if len(value) > MAX_LIST:
            raise SchemaError("over-long list")
        for child in value:
            _check_tree(child, depth + 1)
    elif isinstance(value, str):
        if len(value) > MAX_STRING:
            raise SchemaError("over-long text value")
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise SchemaError("number out of range")
    elif not (value is None or isinstance(value, (bool, int))):
        raise SchemaError("unexpected value type")


def _identifier(value, what):
    """Names are upper-case words; unreleased ones show up as bare numbers."""
    if isinstance(value, int) and not isinstance(value, bool):
        return
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise SchemaError(f"{what} is not a plain identifier")


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or abs(value) > 1_000_000:
        raise SchemaError(f"{what} is not a sensible number")


def _section(data, key):
    value = data.get(key)
    if value is not None and not isinstance(value, dict):
        raise SchemaError(f"{key} is not an object")
    return value


def _check_used_fields(data):
    """The fields that end up in text on the page get the narrowest rules."""
    pokemon = _section(data, "pokemonSettings")
    if pokemon is not None:
        for key in ("pokemonId", "form", "type", "type2"):
            if key in pokemon:
                _identifier(pokemon[key], key)
        stats = pokemon.get("stats", {})
        if not isinstance(stats, dict):
            raise SchemaError("stats is not an object")
        for key, value in stats.items():
            _number(value, key)
        for key in ("quickMoves", "cinematicMoves", "eliteQuickMove", "eliteCinematicMove",
                    "tempEvoOverrides"):
            if not isinstance(pokemon.get(key, []), list):
                raise SchemaError(f"{key} is not a list")
        for key in ("quickMoves", "cinematicMoves", "eliteQuickMove", "eliteCinematicMove"):
            for move in pokemon.get(key, []):
                _identifier(move, key)
        for override in pokemon.get("tempEvoOverrides", []):
            if not isinstance(override, dict):
                raise SchemaError("tempEvoOverrides holds something other than objects")
            if "tempEvoId" in override:
                _identifier(override["tempEvoId"], "tempEvoId")
    for key in ("moveSettings", "combatMove"):
        move = _section(data, key)
        if move is None:
            continue
        for field in ("pokemonType", "type", "movementId", "uniqueId"):
            if field in move:
                _identifier(move[field], field)
        for field in ("power", "energyDelta", "durationMs", "durationTurns"):
            if field in move:
                _number(move[field], field)
    item = _section(data, "itemSettings")
    if item is not None and "itemId" in item:
        _identifier(item["itemId"], "itemId")


def validate(game_master) -> list:
    if not isinstance(game_master, list):
        raise SchemaError("the file is not a list")
    if not MIN_TEMPLATES <= len(game_master) <= MAX_TEMPLATES:
        raise SchemaError(f"{len(game_master)} templates is outside the expected range")
    seen = set()
    for entry in game_master:
        if not isinstance(entry, dict) or set(entry) != {"templateId", "data"}:
            raise SchemaError("an entry is not {templateId, data}")
        template_id, data = entry["templateId"], entry["data"]
        if not isinstance(template_id, str) or not TEMPLATE_ID.fullmatch(template_id):
            raise SchemaError("a templateId has unexpected characters")
        if template_id in seen:
            raise SchemaError(f"templateId appears twice: {template_id}")
        seen.add(template_id)
        if not isinstance(data, dict) or data.get("templateId", template_id) != template_id:
            raise SchemaError(f"data does not match its templateId: {template_id}")
        _check_tree(data, 2)
        _check_used_fields(data)
    return game_master


def load(raw: bytes) -> list:
    if len(raw) > FILE_MAX_BYTES:
        raise SchemaError("file too large")
    return validate(parse_json(raw))
