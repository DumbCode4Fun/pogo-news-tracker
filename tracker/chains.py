"""Linked chains: items from different moments that are about the same thing.

Three ways to link, tried in this order:
1. an article's title contains the whole name of a calendar event, or the whole
   headline of an official post;
2. two titles share enough rare words;
3. a datamined Pokemon, move or item is named by a later title.
Every chain grows around one seed item and new members must match that seed, so
unrelated stories cannot join up through a go-between.
"""

import math
import re
import unicodedata
from datetime import timedelta

from . import model as m
from .model import parse_iso_utc

WINDOW = timedelta(days=150)
MIN_SHARED = 2
MIN_SCORE = 0.62
# A word in more than this share of all titles says nothing about the subject.
COMMON_SHARE = 0.08
# A headline shorter than this is too vague to look for inside other titles.
MIN_HEADLINE_WORDS = 4

MONTHS = frozenset("""
january february march april may june july august september october november december
""".split())

GENERIC = frozenset("""
a an and are as at be by for from get guide how in into is it its new now of off on or our
the their this to up us vs what when where will with you your all more first time back here
pokemon go gp event events day days hour week weekend month monthly season raid raids boss
bosses battle battles max mega shiny shadow research timed field community spotlight super
featured featuring debut debuts debuting arrive arrives arriving return returns returning
coming comes join joins bring brings celebrate celebration bonuses bonus counters tips best
during gameplay update updates news dates announced announcement details game trainer
trainers pass league star legendary dynamax gigantamax monday tuesday wednesday thursday
friday saturday sunday part analysis dataminers datamine discover text texts data stats
changed move moves added form forms costumes files pool typing entries entry
""".split())

STOPWORDS = GENERIC | MONTHS

# Game Master entry titles that name exactly one new thing (see gmdiff.SECTIONS).
_DATAMINED = re.compile(
    r"^(?:New Pokémon data|New Mega data|Shadow data added|New move added|New item added): (.+)$"
)


def words(title: str) -> list:
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return [w for w in re.findall(r"[a-z0-9]{2,}", text) if not re.fullmatch(r"20\d\d", w)]


def tokens(title: str) -> frozenset:
    """The distinctive words of a title."""
    return frozenset(w for w in words(title) if len(w) >= 3 and w.isalpha() and w not in STOPWORDS)


def _anchor_phrase(item) -> frozenset:
    """Words another title must all contain to count as the same subject."""
    if item["source"] == "scrapedduck":
        name = re.sub(r"\([^)]*\)", " ", item["title"])
        phrase = {w for w in words(name) if w != "event"}
        if (item.get("event") or {}).get("type") == "season":
            phrase.add("season")
        # "Max Battle Day" or "Super Mega Raid Day" alone could be anything.
        return frozenset(phrase) if len(phrase) >= 2 and phrase - GENERIC else frozenset()
    if item["source"] == "official":
        phrase = frozenset(words(item["title"]))
        return phrase if len(phrase) >= MIN_HEADLINE_WORDS else frozenset()
    return frozenset()


def build_chains(items: list) -> list:
    """Return chains as {"id", "title", "items": [ids oldest first]}."""
    token_map = {item["id"]: tokens(item["title"]) for item in items}
    word_map = {item["id"]: frozenset(words(item["title"])) for item in items}
    counts = {}
    for found in token_map.values():
        for word in found:
            counts[word] = counts.get(word, 0) + 1
    total = max(len(items), 1)
    ceiling = max(6, total * COMMON_SHARE)
    weight = {w: math.log((total + 1) / c) for w, c in counts.items() if c <= ceiling}
    useful = {i: frozenset(w for w in found if w in weight) for i, found in token_map.items()}

    def score(a, b):
        shared = useful[a] & useful[b]
        if len(shared) < MIN_SHARED:
            return 0.0
        smaller = min(sum(weight[w] for w in useful[a]), sum(weight[w] for w in useful[b]))
        return sum(weight[w] for w in shared) / smaller if smaller else 0.0

    def close(a, b):
        return abs(parse_iso_utc(a["date"]) - parse_iso_utc(b["date"])) <= WINDOW

    # Calendar names are the cleanest subjects, official headlines come next.
    def seed_rank(item):
        rank = {"scrapedduck": 0, "official": 1}.get(item["source"], 2)
        start = (item.get("event") or {}).get("start") or "9999"
        return (rank, start, item["date"], item["id"])

    datamined = [i for i in items if i["source"] == "gamemaster" and _DATAMINED.match(i["title"])]
    skip = {i["id"] for i in datamined}
    chains, anchors, by_word = [], [], {}
    for item in sorted(items, key=seed_rank):
        ident = item["id"]
        if ident in skip:
            continue
        best = None
        # 1. whole name or headline contained; the longest one is the most specific
        longest = 0
        for index, phrase in anchors:
            seed = chains[index][0]
            if item["source"] == "scrapedduck" or not close(item, seed):
                continue
            if len(phrase) > longest and phrase <= word_map[ident]:
                best, longest = index, len(phrase)
        # 2. shared rare words
        if best is None:
            best_score = MIN_SCORE
            candidates = {index for word in useful[ident] for index in by_word.get(word, ())}
            for index in sorted(candidates):
                seed = chains[index][0]
                # Two calendar entries are two separate happenings.
                if not close(item, seed) or item["source"] == seed["source"] == "scrapedduck":
                    continue
                value = score(ident, seed["id"])
                if value >= best_score:
                    best, best_score = index, value
        if best is None:
            chains.append([item])
            index = len(chains) - 1
            if _anchor_phrase(item):
                anchors.append((index, _anchor_phrase(item)))
            for word in useful[ident]:
                by_word.setdefault(word, set()).add(index)
        else:
            chains[best].append(item)

    # 3. what was datamined first and talked about later
    for found in sorted(datamined, key=lambda i: (i["date"], i["id"])):
        subject = frozenset(words(_DATAMINED.match(found["title"]).group(1)))
        later = [
            (item["source"] not in ("scrapedduck", "official"), item["date"], item["id"], index)
            for index, members in enumerate(chains) for item in members
            if item["source"] != "gamemaster" and item["date"] >= found["date"]
            and close(item, found) and subject and subject <= word_map[item["id"]]
        ]
        if later:
            chains[min(later)[3]].append(found)

    result = []
    for members in chains:
        if len(members) < 2:
            continue
        ordered = sorted(members, key=lambda i: (i["date"], i["id"]))
        result.append({
            "id": members[0]["id"],
            "title": members[0]["title"],
            "items": [i["id"] for i in ordered],
        })
    return result


# Order of the stages as they usually happen, used to name each step of a chain.
STAGE = {m.DATAMINE: "Datamined", m.LEAK: "Leaked", m.TEASE: "Teased",
         m.OFFICIAL: "Announced", m.RUMOR: "Discussed"}
