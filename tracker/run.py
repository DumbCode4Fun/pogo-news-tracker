"""One run: fetch each source, tag, merge into the saved list, rebuild the site."""

import json
from datetime import datetime, timezone
from pathlib import Path

from . import alerts, build, storage, summarize
from .fetch import Fetcher
from .model import iso_utc, one_line, parse_iso_utc
from .sources import REGISTRY, Context


def load_config(root: Path) -> dict:
    return json.loads((root / "config.json").read_text(encoding="utf-8"))


def load_status(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def repo_url(env) -> str:
    repo = env.get("GITHUB_REPOSITORY", "")
    server = env.get("GITHUB_SERVER_URL", "https://github.com")
    return f"{server}/{repo}" if repo else ""


def _alertable(added, now):
    """Old entries picked up late (a newly added source) are not worth an alert."""
    return [i for i in added
            if (now - parse_iso_utc(i["date"])).days <= alerts.RECENT_DAYS]


def _public_error(exc, root: Path) -> str:
    """Errors are published on the page, so folder names must not travel with them."""
    text = f"{type(exc).__name__}: {exc}"
    for folder, short in ((root, "."), (Path.home(), "~")):
        for spelling in (str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\")):
            text = text.replace(spelling, short)
    return one_line(text)


def run(root: Path, env, only=None, fetcher=None, now=None, send_alerts=True) -> int:
    """Returns the process exit code: 1 when every source tried has failed."""
    config = load_config(root)
    data_dir = root / "data"
    items_path, status_path = data_dir / "items.json", data_dir / "status.json"
    store = storage.load_items(items_path)
    first_run = not store["items"]
    status = load_status(status_path)
    fetcher = fetcher or Fetcher()
    now = now or datetime.now(timezone.utc)

    wanted = [n for n in REGISTRY
              if (n in only if only else config["sources"].get(n, {}).get("enabled"))]
    added, saves, failures = [], [], 0
    for name in wanted:
        module = REGISTRY[name]
        context = Context(fetcher, now, data_dir, config["sources"].get(name, {}), env, store)
        entry = dict(status.get(name, {}), checked=iso_utc(now))
        try:
            result = module.fetch(context)
            new = storage.merge(store, result.items, now)
        except Exception as exc:  # one broken source must never stop the others
            failures += 1
            entry.update(ok=False, error=_public_error(exc, root))
            print(f"::warning::{module.NAME} failed: {entry['error']}"
                  if env.get("GITHUB_ACTIONS") else
                  f"warning: {module.NAME} failed: {entry['error']}")
        else:
            added.extend(new)
            if result.save:
                saves.append(result.save)
            entry.update(ok=True, error=None, success=iso_utc(now), fetched=len(result.items))
            print(f"{module.NAME}: {len(result.items)} read, {len(new)} new")
        status[name] = entry

    summarize.summarize(store["items"], config, env, now)

    # Items first: source state must never move past items that were not stored.
    if failures < len(wanted):
        storage.save_items(items_path, store)
    for save in saves:
        save()
    storage.write_text_atomic(status_path, json.dumps(status, ensure_ascii=False, indent=1) + "\n")
    data = build.build(root, store, status, config, repo_url(env))
    print(f"{len(added)} new, {len(store['items'])} saved, {len(data['chains'])} linked chains; "
          "site rebuilt in dist/")

    if send_alerts and not first_run:
        alerts.send(_alertable(added, now), env)
    if not wanted:
        print("warning: no source is enabled")
    return 1 if wanted and failures == len(wanted) else 0
