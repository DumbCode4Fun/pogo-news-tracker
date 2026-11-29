"""One entry for a video that was uploaded twice.

The official channel often posts the same video twice on the same day (probably
a normal and a short version). Entries of these sources that share a title and a
publication day become one, which keeps every link: the kept entry lists the
others under "also". Their ids are remembered so a later run does not add them
again or report them as new.
"""

import unicodedata

SOURCES = ("youtube",)


def _key(item):
    if item["source"] not in SOURCES or not item.get("published"):
        return None
    title = " ".join(unicodedata.normalize("NFKC", item["title"]).casefold().split())
    return item["source"], item["published"][:10], title


def folded_ids(items) -> set:
    return {extra["id"] for item in items for extra in item.get("also", [])}


def fold(items: list) -> list:
    """Return the items with duplicates combined. Running it again changes nothing."""
    groups = {}
    for item in items:
        key = _key(item)
        if key:
            groups.setdefault(key, []).append(item)
    dropped = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        # The entry seen first stays, so nothing a visitor already knows changes.
        kept, *others = sorted(group, key=lambda i: (i["first_seen"], i["published"], i["id"]))
        links = {extra["id"]: extra for extra in kept.get("also", [])}
        for other in others:
            links[other["id"]] = {"id": other["id"], "url": other["url"]}
            links.update({extra["id"]: extra for extra in other.get("also", [])})
            if not kept["summary"]:
                kept["summary"] = other["summary"]
            dropped.add(other["id"])
        links.pop(kept["id"], None)
        kept["also"] = list(links.values())
    return [item for item in items if item["id"] not in dropped]
