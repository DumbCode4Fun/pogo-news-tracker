"""Command line: python -m tracker run | build | serve | test-alert | app | backfill"""

import argparse
import functools
import http.server
import json
import os
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

from . import alerts, appcompare, backfill, build, phone, run, storage
from .fetch import Fetcher
from .sources import REGISTRY

ROOT = Path(__file__).resolve().parent.parent


def serve(port):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler,
                                directory=str(ROOT / "dist"))
    handler.func.extensions_map[".js"] = "text/javascript"
    # Loopback only: this preview is not meant to be reachable from the network.
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"Serving http://127.0.0.1:{port} (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def compare_app(args, parser) -> int:
    baseline = ROOT / "local" / "app_baseline.json"
    entries = ROOT / "data" / "app_items.json"
    now = datetime.now(timezone.utc)
    try:
        if args.apk:
            if not args.version_name or args.version_code is None:
                parser.error("--apk needs --version-name and --version-code")
            version = {"name": args.version_name, "code": args.version_code}
            print(appcompare.compare(args.apk, version, baseline, entries, now))
            return 0
        device = phone.Phone(args.from_phone)
        version = device.version()
        if baseline.exists():
            known = json.loads(baseline.read_text(encoding="utf-8"))["version"]
            if known["code"] == version["code"]:
                print(f"Version {version['name']} is already the baseline; nothing to copy.")
                return 0
        print(f"Copying version {version['name']} from the phone (about 200 MB)...")
        baseline.parent.mkdir(parents=True, exist_ok=True)
        # The copies are removed again as soon as they have been read.
        with tempfile.TemporaryDirectory(dir=baseline.parent) as folder:
            print(appcompare.compare(device.copy_app(Path(folder)), version, baseline,
                                     entries, now))
        return 0
    except (appcompare.AppError, phone.PhoneError, OSError, ValueError) as exc:
        print(f"app comparison failed: {exc}")
        return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tracker", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="fetch all sources and rebuild the site")
    run_parser.add_argument("--only", action="append", choices=sorted(REGISTRY),
                            help="run just this source, even if disabled (repeatable)")
    run_parser.add_argument("--no-alerts", action="store_true")
    commands.add_parser("build", help="rebuild the site from the saved list, no fetching")
    commands.add_parser("test-alert", help="send a sample message to the configured alerts")
    app_parser = commands.add_parser("app", help="compare the installed game with the last version")
    source = app_parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-phone", metavar="MODEL",
                        help="read the game from the connected phone of this model (read-only)")
    source.add_argument("--apk", nargs="+", type=Path, help="app files already on this computer")
    app_parser.add_argument("--version-name", help="with --apk, for example 0.439.0")
    app_parser.add_argument("--version-code", type=int, help="with --apk, a number that only grows")
    past_parser = commands.add_parser("backfill", help="collect events that are already over")
    past_parser.add_argument("--since", type=date.fromisoformat, required=True,
                             help="first day to cover, as 2026-09-01")
    serve_parser = commands.add_parser("serve", help="preview the built site on this PC")
    serve_parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.command == "run":
        return run.run(ROOT, os.environ, only=args.only, send_alerts=not args.no_alerts)
    if args.command == "app":
        return compare_app(args, parser)
    if args.command == "test-alert":
        return alerts.send_test(os.environ)
    if args.command == "build":
        config = run.load_config(ROOT)
        data = build.build(ROOT, storage.load_items(ROOT / "data" / "items.json"),
                           run.load_status(ROOT / "data" / "status.json"), config,
                           run.repo_url(os.environ))
        print(f"{len(data['items'])} items, site rebuilt in dist/")
        return 0
    if args.command == "backfill":
        backfill.backfill(ROOT, Fetcher(delay=2.5), datetime.now(timezone.utc), args.since)
        return 0
    serve(args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
