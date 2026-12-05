"""Which sources tend to be right: early claims that were later announced.

An "early claim" is a datamine, leak, rumor or tease that nothing official had covered
yet. It counts as announced when its chain later gains an official post or a
calendar entry. Not announced yet is not the same as wrong, and a claim can only
be counted if the tracker is able to link it.
"""

from . import mentions
from . import model as m

CLAIMS = (m.DATAMINE, m.LEAK, m.RUMOR, m.TEASE)
OFFICIAL_SOURCES = ("official", "eventsites", "scrapedduck", "youtube")


def _announces(item):
    return item["source"] in OFFICIAL_SOURCES and item["label"] == m.OFFICIAL


def _linkable(item):
    # Grouped or technical game file entries name nothing, so they can never link.
    if item["source"] in ("gamemaster", "appcompare", "assets"):
        return mentions.subject_of(item) is not None
    return True


def track_record(items, chains) -> list:
    by_id = {i["id"]: i for i in items}
    chain_of = {ident: chain for chain in chains for ident in chain["items"]}
    tally = {}
    for item in items:
        if item["label"] not in CLAIMS or not _linkable(item):
            continue
        others = [by_id[i] for i in chain_of.get(item["id"], {}).get("items", [])
                  if i != item["id"]]
        official = [o for o in others if _announces(o)]
        if any(o["date"] <= item["date"] for o in official):
            continue  # already announced, so this was not an early claim
        counts = tally.setdefault((item["source"], item["label"]), [0, 0])
        counts[0] += 1
        counts[1] += bool(official)
    return [{"source": source, "label": label, "claims": claims, "announced": announced}
            for (source, label), (claims, announced) in sorted(tally.items())]
