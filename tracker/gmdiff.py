"""Turn two Game Master files into readable "what changed" entries.

A Game Master file is a list of {"templateId": ..., "data": {...}} entries.
`snapshot` reduces it to a hash per template plus the few fields we describe;
`diff_to_items` compares two snapshots.
"""

import hashlib
import json
import re

from . import model as m

# Above this many changes of one kind in one batch, they are listed in one entry.
GROUP_LIMIT = 12

_POKEMON_ID = re.compile(r"^V\d{4}_POKEMON_(.+)$")
_MOVE_ID = re.compile(r"^(COMBAT_)?V\d{4}_MOVE_(.+)$")
# Internal bookkeeping that changes constantly and means nothing to players.
_NOISE = re.compile(r"(BATCH_ID|EXPERIMENT|^AB_|_AB_TEST)", re.IGNORECASE)

MOVE_LISTS = {
    "quickMoves": "fast moves",
    "cinematicMoves": "charged moves",
    "eliteQuickMove": "elite fast moves",
    "eliteCinematicMove": "elite charged moves",
}
STAT_NAMES = {"baseAttack": "Attack", "baseDefense": "Defense", "baseStamina": "Stamina"}
MOVE_FIELDS = {
    "pve": {"power": "power", "energyDelta": "energy", "durationMs": "duration (ms)",
            "pokemonType": "type"},
    "pvp": {"power": "power", "energyDelta": "energy", "durationTurns": "extra turns",
            "type": "type", "buffs": "stat effects"},
}


def _has_word(template_id: str, words: str) -> bool:
    """Whole words only: CHANDELURE must not count as a LURE."""
    return re.search(rf"(?<![A-Z])(?:{words})S?(?![A-Z])", template_id) is not None


def pretty(identifier) -> str:
    text = str(identifier)
    text = re.sub(r"_FAST$", "", text)
    text = re.sub(r"^(POKEMON_TYPE_|ITEM_)", "", text)
    return text.replace("_", " ").title()


def _extract(template_id, data):
    pokemon = data.get("pokemonSettings")
    if _POKEMON_ID.match(template_id) and isinstance(pokemon, dict):
        name = _POKEMON_ID.match(template_id).group(1)
        species = str(pokemon.get("pokemonId", name))
        if species.isdigit():
            species = name
        form = str(pokemon.get("form", ""))
        if form.startswith(species + "_"):
            form = form[len(species) + 1:]
        elif name.startswith(species + "_"):
            form = name[len(species) + 1:]
        elif form.isdigit():
            form = ""
        fields = {
            "species": species,
            "form": "" if form == "NORMAL" else form,
            "types": [t for t in (pokemon.get("type"), pokemon.get("type2")) if t],
            "stats": {k: v for k, v in (pokemon.get("stats") or {}).items() if k in STAT_NAMES},
            "shadow": bool(pokemon.get("shadow")),
            "megas": sorted(
                str(o.get("tempEvoId")) for o in pokemon.get("tempEvoOverrides") or []
                if o.get("tempEvoId")
            ),
        }
        for key in MOVE_LISTS:
            fields[key] = [str(move) for move in pokemon.get(key) or []]
        return "pokemon", fields

    move_match = _MOVE_ID.match(template_id)
    if move_match:
        mode = "pvp" if move_match.group(1) else "pve"
        move = data.get("combatMove" if mode == "pvp" else "moveSettings")
        if isinstance(move, dict):
            fields = {k: move.get(k) for k in MOVE_FIELDS[mode] if move.get(k) is not None}
            fields["name"] = move_match.group(2)
            return mode, fields

    item = data.get("itemSettings")
    if isinstance(item, dict):
        return "item", {"name": str(item.get("itemId", template_id))}
    return "other", {}


def snapshot(game_master) -> dict:
    """{templateId: {"h": hash, "k": kind, "f": fields}}"""
    if not isinstance(game_master, list) or not game_master:
        raise ValueError("Game Master is not a non-empty list")
    result = {}
    for entry in game_master:
        template_id = entry["templateId"]
        if _NOISE.search(template_id):
            continue
        data = entry.get("data") or {}
        blob = json.dumps(data, sort_keys=True, separators=(",", ":"))
        kind, fields = _extract(template_id, data)
        record = {"h": hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12], "k": kind}
        if fields:
            record["f"] = fields
        result[template_id] = record
    if not result:
        raise ValueError("Game Master holds no usable templates")
    return result


def _pokemon_name(fields):
    name = pretty(fields["species"])
    return f"{name} ({pretty(fields['form'])})" if fields.get("form") else name


def _pokemon_changes(old, new):
    changes = []
    if old.get("types") != new.get("types"):
        changes.append(("types", "type " + " / ".join(map(pretty, old.get("types", [])))
                        + " → " + " / ".join(map(pretty, new.get("types", [])))))
    for key, label in STAT_NAMES.items():
        before, after = old.get("stats", {}).get(key), new.get("stats", {}).get(key)
        if before != after:
            changes.append(("stats", f"{label} {before or 0} → {after or 0}"))
    for key, label in MOVE_LISTS.items():
        before, after = set(old.get(key, [])), set(new.get(key, []))
        if after - before:
            changes.append(("moves", f"new {label}: " + ", ".join(sorted(map(pretty, after - before)))))
        if before - after:
            changes.append(("moves", f"removed {label}: " + ", ".join(sorted(map(pretty, before - after)))))
    if new.get("shadow") and not old.get("shadow"):
        changes.append(("shadow", "Shadow data added"))
    added = set(new.get("megas", [])) - set(old.get("megas", []))
    if added:
        changes.append(("mega", "new temporary evolution: "
                        + ", ".join(sorted(pretty(a.replace("TEMP_EVOLUTION_", "")) for a in added))))
    return changes


def _move_changes(old, new, mode):
    changes = []
    prefix = "Raids and gyms" if mode == "pve" else "Trainer battles"
    for key, label in MOVE_FIELDS[mode].items():
        before, after = old.get(key), new.get(key)
        if before == after:
            continue
        if key in ("type", "pokemonType"):
            before, after = pretty(before), pretty(after)
        if key == "buffs":
            changes.append(f"{prefix}: stat effects changed")
        else:
            changes.append(f"{prefix}: {label} {0 if before is None else before} → "
                           f"{0 if after is None else after}")
    return changes


def _move_line(fields_by_mode):
    parts = []
    for mode, prefix in (("pve", "Raids and gyms"), ("pvp", "Trainer battles")):
        fields = fields_by_mode.get(mode)
        if fields is None:
            continue
        move_type = pretty(fields.get("pokemonType") or fields.get("type") or "")
        bits = [move_type] if move_type else []
        bits.append(f"power {fields.get('power', 0)}")
        bits.append(f"energy {fields.get('energyDelta', 0)}")
        parts.append(f"{prefix}: " + ", ".join(bits))
    return ". ".join(parts)


def _collect(old, new):
    """Group every difference as {section: [(name, detail)]}."""
    sections = {}

    def add(section, name, detail):
        sections.setdefault(section, []).append((name, detail))

    known_species = {r["f"]["species"] for r in old.values() if r["k"] == "pokemon"}
    new_species, new_forms, new_moves = {}, {}, {}
    move_changes = {}

    for template_id in sorted(new.keys() - old.keys()):
        record = new[template_id]
        kind, fields = record["k"], record.get("f", {})
        if kind == "pokemon":
            if fields["species"] not in known_species:
                new_species.setdefault(fields["species"], fields)
            elif fields["form"]:
                new_forms.setdefault(_pokemon_name(fields), fields)
        elif kind in ("pve", "pvp"):
            new_moves.setdefault(fields["name"], {})[kind] = fields
        elif kind == "item":
            add("new-item", pretty(fields["name"]), "")
        else:
            add("new-other", template_id, "")

    for fields in new_species.values():
        detail = " / ".join(map(pretty, fields["types"]))
        stats = fields.get("stats") or {}
        if stats:
            detail += ", " + ", ".join(
                f"{label} {stats[k]}" for k, label in STAT_NAMES.items() if k in stats)
        add("new-species", pretty(fields["species"]), detail)
    for name, fields in new_forms.items():
        add("new-form", name, " / ".join(map(pretty, fields["types"])))

    known_moves = {r["f"]["name"] for r in old.values() if r["k"] in ("pve", "pvp")}
    for name, modes in new_moves.items():
        section = "move-extended" if name in known_moves else "new-move"
        add(section, pretty(name), _move_line(modes))

    pokemon_changes = {}
    for template_id in sorted(new.keys() & old.keys()):
        before, after = old[template_id], new[template_id]
        if before["h"] == after["h"]:
            continue
        kind = after["k"]
        if kind != before["k"]:
            add("changed-other", template_id, "")
        elif kind == "pokemon":
            # A species often has a duplicate "normal form" template; the name merges them.
            for group, text in _pokemon_changes(before["f"], after["f"]):
                found = pokemon_changes.setdefault((group, _pokemon_name(after["f"])), [])
                if text not in found:
                    found.append(text)
        elif kind in ("pve", "pvp"):
            found = _move_changes(before["f"], after["f"], kind)
            if found:
                move_changes.setdefault(pretty(after["f"]["name"]), []).extend(found)
        else:
            add("changed-other", template_id, "")

    for (group, name), texts in sorted(pokemon_changes.items()):
        add("pokemon-" + group, name, "; ".join(texts))
    for name, texts in sorted(move_changes.items()):
        add("move-changed", name, "; ".join(texts))
    for template_id in sorted(old.keys() - new.keys()):
        add("removed", template_id, "")
    return sections


# section: (topic, single title, grouped title)
SECTIONS = {
    "new-species": (m.POKEMON, "New Pokémon data: {name}", "{n} new Pokémon in the game files"),
    "new-form": (m.POKEMON, "New form data: {name}", "{n} new Pokémon forms and costumes"),
    "pokemon-mega": (m.POKEMON, "New Mega data: {name}", "New Mega data for {n} Pokémon"),
    "pokemon-shadow": (m.POKEMON, "Shadow data added: {name}", "Shadow data added for {n} Pokémon"),
    "pokemon-stats": (m.POKEMON, "Stats changed: {name}", "Stats changed for {n} Pokémon"),
    "pokemon-types": (m.POKEMON, "Typing changed: {name}", "Typing changed for {n} Pokémon"),
    "pokemon-moves": (m.POKEMON, "Move pool changed: {name}", "Move pools changed for {n} Pokémon"),
    "new-move": (m.FEATURES, "New move added: {name}", "{n} new moves added"),
    "move-extended": (m.FEATURES, "Move data extended: {name}", "Move data extended for {n} moves"),
    "move-changed": (m.FEATURES, "Move changed: {name}", "{n} moves changed"),
    "new-item": (m.ITEMS, "New item added: {name}", "{n} new items added"),
}


def _other_summary(entries, limit=8):
    names = [name for name, _ in entries]
    text = ", ".join(names[:limit])
    return text + (f" and {len(names) - limit} more" if len(names) > limit else "")


def diff_to_items(old, new, batch, moment, url) -> list:
    sections = _collect(old, new)
    items = []

    def add(key, title, topic, summary):
        items.append(m.make_item(
            source="gamemaster", key=f"{batch}|{key}", title=title, url=url,
            label=m.DATAMINE, topic=topic, published=moment, summary=summary))

    for section, (topic, single, grouped) in SECTIONS.items():
        entries = sections.get(section)
        if not entries:
            continue
        if len(entries) > GROUP_LIMIT:
            add(section, grouped.format(n=len(entries)), topic,
                _other_summary(entries, limit=40))
        else:
            for name, detail in entries:
                add(f"{section}|{name}", single.format(name=name), topic, detail)

    for section, verb in (("new-other", "added"), ("changed-other", "changed"),
                          ("removed", "removed")):
        entries = sections.get(section)
        if not entries:
            continue
        # Template ids carry the meaning here, so sort them into rough topics.
        buckets = {}
        for entry in entries:
            name = entry[0].upper()
            if _has_word(name, "RAID|MAX_BATTLE|BREAD"):
                topic = m.RAIDS
            elif _has_word(name, "IAP|STORE|SHOP|SKU|BUNDLE|VS_PASS|BATTLE_PASS"):
                topic = m.SHOP
            elif _has_word(name, "EVENT|QUEST|CAMPAIGN"):
                topic = m.EVENTS
            elif name.startswith("ITEM_") or _has_word(name, "INCENSE|LURE|STICKER|AVATAR"):
                topic = m.ITEMS
            else:
                topic = m.FEATURES
            buckets.setdefault(topic, []).append(entry)
        for topic, group in buckets.items():
            noun = "entry" if len(group) == 1 else "entries"
            add(f"{section}|{topic}",
                f"Game files: {len(group)} other {noun} {verb} ({topic})",
                topic, _other_summary(group))
    return items
