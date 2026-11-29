"""Does a later news item talk about something that was datamined?

A wrong link is worse than a missing one, so every rule here leans towards
saying no:
- the full name must appear as whole words, in order;
- new Mega or Shadow data is only about "Mega X" or "Shadow X";
- move names are ordinary words, so an excerpt (and a one-word move even in a
  title) needs "attack" or "move" right beside the name;
- one-word item names are never matched;
- a title match always beats an excerpt match;
- excerpts are ignored for roundups, passing comparisons, short one-word names
  and names that turn up in many items.
"""

import re
import unicodedata
from typing import NamedTuple

# Game Master entry titles that name exactly one new thing (see gmdiff.SECTIONS).
_ENTRY = re.compile(
    r"^(New Pokémon data|New Mega data|Shadow data added|New move added|New item added): (.+)$"
)
_KIND = {"New Pokémon data": "pokemon", "New Mega data": "mega", "Shadow data added": "shadow",
         "New move added": "move", "New item added": "item"}

# A one-word Pokemon name shorter than this is not looked for in excerpts.
MIN_EXCERPT_WORD = 5
# A name found in more items than this says too little about which story is meant.
MAX_EXCERPT_SPREAD = 6

_ROUNDUP = re.compile(
    r"\bthis week\b|\bevents, raids\b|\b(content|monthly) update\b|\broundup\b", re.IGNORECASE)
# The name is only there to compare with, as advice on what to battle with, or as
# the Pokemon to evolve in order to get something else.
_PASSING = re.compile(
    r"\b(?:(?:like|such as|similar to|unlike|than|compared (?:to|with)|as with|reminiscent of|"
    r"counters?(?: include| are)?|weak (?:to|against))\b[^.!?;]{0,40}|evolv(?:e|ing)\s+)$",
    re.IGNORECASE)


class Subject(NamedTuple):
    kind: str
    parts: tuple  # the words of the name, as written in the entry


def _plain(text: str) -> str:
    """Remove accents but keep capital letters."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def subject_of(item):
    match = _ENTRY.match(item["title"])
    if not match:
        return None
    parts = tuple(re.findall(r"[A-Za-z0-9]+", _plain(match.group(2))))
    return Subject(_KIND[match.group(1)], parts) if parts else None


def _name_pattern(parts) -> str:
    # "Ho Oh" must find "Ho-Oh" and "Mr Mime" must find "Mr. Mime"; "Mew" must
    # not be found inside "Mewtwo".
    return r"(?<![\w-])" + r"[ .’'\-]+".join(map(re.escape, parts)) + r"(?![\w-])"


def _with_cue(name: str) -> str:
    return rf"(?:\b(?i:attacks?|move)\s+{name}|{name}\s+(?i:attack|move)\b)"


def in_title(subject: Subject, title: str) -> bool:
    title = _plain(title)
    # Headlines vary their capitals, so names are matched without regard to them.
    name = f"(?i:{_name_pattern(subject.parts)})"
    if subject.kind == "item" and len(subject.parts) < 2:
        return False
    if subject.kind == "move" and len(subject.parts) < 2:
        return re.search(_with_cue(name), title) is not None
    if subject.kind in ("mega", "shadow"):
        # The qualifier has to belong to this name: "Mega Clefable", or
        # "Clefable Super Mega Raid Day". Another Pokemon's "Mega" does not count.
        kind = rf"(?i:{subject.kind})"
        name = (rf"(?:\b{kind}\s+{name}"
                rf"|{name}\s+(?:(?i:super)\s+)?{kind}\s+(?i:raids?|evolution)\b)")
    return re.search(name, title) is not None


def excerpt_pattern(subject: Subject):
    """Case matters in running text. None: this name is too vague to look for."""
    name = _name_pattern(subject.parts)
    if subject.kind in ("mega", "shadow"):
        return re.compile(rf"(?<![\w-]){subject.kind.title()}\s+{name}")
    if subject.kind == "move":
        return re.compile(_with_cue(name))
    if len(subject.parts) < 2:
        if subject.kind == "item" or len(subject.parts[0]) < MIN_EXCERPT_WORD:
            return None
    return re.compile(name)


def in_excerpt(pattern, summary: str) -> bool:
    text = _plain(summary)
    return any(not _PASSING.search(text[:found.start()]) for found in pattern.finditer(text))


def first_mention(subject: Subject, later: list, news: list):
    """The item to link to: official and calendar first, then the earliest."""
    def preference(item):
        return (item["source"] not in ("scrapedduck", "official"), item["date"], item["id"])

    titled = [i for i in later if in_title(subject, i["title"])]
    if titled:
        return min(titled, key=preference)
    pattern = excerpt_pattern(subject)
    if pattern is None:
        return None
    spread = sum(bool(pattern.search(_plain(f"{i['title']} . {i['summary']}"))) for i in news)
    if spread > MAX_EXCERPT_SPREAD:
        return None
    quoted = [i for i in later
              if not _ROUNDUP.search(i["title"]) and in_excerpt(pattern, i["summary"])]
    return min(quoted, key=preference) if quoted else None
