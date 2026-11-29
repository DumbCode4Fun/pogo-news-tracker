"""Command line: python -m tracker run | build | serve | test-alert"""

import argparse
import functools
import http.server
import os
import sys
from pathlib import Path

from . import alerts, build, run, storage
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tracker", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="fetch all sources and rebuild the site")
    run_parser.add_argument("--only", action="append", choices=sorted(REGISTRY),
                            help="run just this source, even if disabled (repeatable)")
    run_parser.add_argument("--no-alerts", action="store_true")
    commands.add_parser("build", help="rebuild the site from the saved list, no fetching")
    commands.add_parser("test-alert", help="send a sample message to the configured alerts")
    serve_parser = commands.add_parser("serve", help="preview the built site on this PC")
    serve_parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.command == "run":
        return run.run(ROOT, os.environ, only=args.only, send_alerts=not args.no_alerts)
    if args.command == "test-alert":
        return alerts.send_test(os.environ)
    if args.command == "build":
        config = run.load_config(ROOT)
        data = build.build(ROOT, storage.load_items(ROOT / "data" / "items.json"),
                           run.load_status(ROOT / "data" / "status.json"), config,
                           run.repo_url(os.environ))
        print(f"{len(data['items'])} items, site rebuilt in dist/")
        return 0
    serve(args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
