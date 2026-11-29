"""Rebuild the static site: copy site/ to dist/ and write dist/data.json."""

import json
import shutil
from pathlib import Path

from . import chains, model, record
from .sources import REGISTRY
from .storage import write_text_atomic


def site_data(store, status, config, repo_url=""):
    items = store["items"]
    linked = chains.build_chains(items)
    chain_of = {ident: chain["id"] for chain in linked for ident in chain["items"]}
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
        "items": [dict(item, chain=chain_of.get(item["id"])) for item in items],
        "chains": linked,
        "record": record.track_record(items, linked),
    }


def build(root: Path, store, status, config, repo_url=""):
    dist = root / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    for source in (root / "site").iterdir():
        if source.is_file():
            shutil.copyfile(source, dist / source.name)
    data = site_data(store, status, config, repo_url)
    write_text_atomic(dist / "data.json",
                      json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    return data
