"""Datamine tracker: what changed between two community Game Master files.

The repository's small timestamp.json says whether there is a new file, so the
large GAME_MASTER.json is only downloaded when something actually changed. Only
a compact snapshot of it is stored (data/gm_snapshot.json).

The address is fixed here on purpose: config.json cannot point it elsewhere.
Every download is checked by tracker.gmschema, and anything unexpected leaves
the saved snapshot and the news list untouched.
"""

import json
from datetime import datetime, timedelta, timezone

from .. import gmschema
from ..gmdiff import diff_to_items, snapshot
from ..storage import write_text_atomic
from . import Result, SourceError

NAME = "Game Master changes"
BASE = "https://raw.githubusercontent.com/alexelgt/game_masters/master/"
HISTORY = "https://github.com/alexelgt/game_masters/commits/master/GAME_MASTER.json"
SNAPSHOT_FILE = "gm_snapshot.json"
# A file that shrinks or grows this much since the last one is broken, not news.
MIN_SIZE_RATIO = 0.8
MAX_SIZE_RATIO = 1.5


def load_snapshot(path):
    if not path.exists():
        return None
    return gmschema.parse_json(path.read_bytes())


def dump_snapshot(state) -> str:
    """One template per line, so git stores each change as a small delta."""
    lines = [
        f"{json.dumps(key)}:{json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))}"
        for key, value in sorted(state["templates"].items())
    ]
    head = json.dumps({k: v for k, v in state.items() if k != "templates"})
    return head[:-1] + ',"templates":{\n' + ",\n".join(lines) + "\n}}\n"


def _upload_time(stamp, now):
    uploaded = stamp.get("uploadTime") or stamp["batchId"]
    try:
        moment = datetime.fromtimestamp(int(uploaded) / 1000, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return now
    return moment if datetime(2016, 7, 1, tzinfo=timezone.utc) < moment < now + timedelta(days=1) \
        else now


def fetch(context) -> Result:
    path = context.data_dir / SNAPSHOT_FILE
    previous = load_snapshot(path)

    try:
        stamp = gmschema.parse_timestamp(
            context.fetcher.get(BASE + "timestamp.json", gmschema.TIMESTAMP_MAX_BYTES))
        batch = stamp["batchId"]
        if previous and previous["batch_id"] == batch:
            return Result([])
        if previous and int(batch) < int(previous["batch_id"]):
            raise SourceError(f"batch {batch} is older than the last one; ignoring it")
        game_master = gmschema.load(
            context.fetcher.get(BASE + "GAME_MASTER.json", gmschema.FILE_MAX_BYTES))
        templates = snapshot(game_master)
    except gmschema.SchemaError as exc:
        raise SourceError(f"file rejected: {exc}") from exc

    if previous:
        before, after = len(previous["templates"]), len(templates)
        if not before * MIN_SIZE_RATIO <= after <= before * MAX_SIZE_RATIO:
            raise SourceError(
                f"new file has {after} templates, the last one had {before}; ignoring it")

    state = {"batch_id": batch, "templates": templates}

    def save():
        write_text_atomic(path, dump_snapshot(state))

    if previous is None:
        print(f"Game Master: baseline of {len(templates)} templates recorded; "
              "changes are reported from the next file on")
        return Result([], save)
    moment = _upload_time(stamp, context.now)
    return Result(diff_to_items(previous["templates"], templates, batch, moment, HISTORY), save)
