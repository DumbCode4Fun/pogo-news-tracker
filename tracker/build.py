"""Rebuild the static site: copy site/ to dist/ and write dist/data.json."""

import hashlib
import json
import re
from pathlib import Path

from . import chains, events, findings, model, record
from .sources import REGISTRY
from .storage import write_text_atomic


def site_data(store, status, config, repo_url="", researched=None):
    researched = researched or {"checked": None, "items": []}
    items = store["items"]
    linked = chains.build_chains(items)
    chain_of = {ident: chain["id"] for chain in linked for ident in chain["items"]}
    grouped = events.build(items)
    sources = {}
    for name, module in REGISTRY.items():
        enabled = bool(config["sources"].get(name, {}).get("enabled"))
        sources[name] = {"name": module.NAME, "enabled": enabled, **status.get(name, {})}
    return {
        "updated": store["updated"],
        "labels": model.LABELS,
        "topics": model.TOPICS,
        "stages": chains.STAGE,
        "sources": sources,
        "repoUrl": repo_url,
        # Researched findings join the page only: no chains, events or "new" marks.
        "items": [dict(item, chain=chain_of.get(item["id"]),
                       about=grouped["about"].get(item["id"]),
                       covers=grouped["covers"].get(item["id"], []))
                  for item in [*items, *researched["items"]]],
        "findingsChecked": researched["checked"],
        "events": grouped["events"],
        "stories": grouped["stories"],
        "eventGroups": events.GROUPS,
        "chains": linked,
        "record": record.track_record(items, linked),
    }


# Quoted names of the page's own files, in the page and in module imports.
_ASSET = re.compile(r"""(["'])((?:\./)?[a-z]+\.(?:js|css))\1""")


def copy_site(site: Path, dist: Path):
    """Copy the page, stamping its file references with the version of the files.

    Browsers cache scripts for a while. Without the stamp a visitor could get a
    new page with an old script, or the reverse, just after an update.
    """
    files = {path.name: path.read_bytes() for path in sorted(site.iterdir()) if path.is_file()}
    version = hashlib.sha1(b"".join(files.values())).hexdigest()[:10]
    for name, content in files.items():
        if name.endswith((".html", ".js")):
            text = _ASSET.sub(
                lambda found: f"{found[1]}{found[2]}?v={version}{found[1]}"
                if found[2].removeprefix("./") in files else found[0],
                content.decode("utf-8"))
            content = text.encode("utf-8")
        (dist / name).write_bytes(content)


def build(root: Path, store, status, config, repo_url=""):
    dist = root / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    copy_site(root / "site", dist)
    try:
        researched = findings.load(root / "data")
    except findings.FindingError as exc:  # the news must still be published
        print(f"warning: past findings left out: {model.one_line(exc)}")
        researched = None
    data = site_data(store, status, config, repo_url, researched)
    write_text_atomic(dist / "data.json",
                      json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return data
