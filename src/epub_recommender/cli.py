"""Command line entry point. Each stage (ingest, catalog, enrich, ...) becomes a subcommand here (ADR-001)."""
from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from getpass import getpass
from importlib.metadata import version

from . import api_keys, config, db, logs, server
from .errors import AppError

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="epub-recommender", description="Recommends books you already own.")
    parser.add_argument("--version", action="version", version=version("epub-recommender"))
    parser.set_defaults(run=serve, no_browser=False)  # what run.bat does when it's double-clicked
    commands = parser.add_subparsers(title="commands")
    start = commands.add_parser("serve", help="open the recommender in your browser (the default)")
    start.add_argument("--no-browser", action="store_true", help="only print the address")
    key = commands.add_parser("set-key", help="save your AI provider's API key in Windows Credential Manager")
    key.add_argument("provider", choices=config.PROVIDERS)
    key.set_defaults(run=set_key)
    return parser


def serve(args: argparse.Namespace) -> None:
    app = config.load().app
    db.prepare(db.DATABASE_PATH, app.backups_to_keep)
    server.serve(app.port, open_browser=not args.no_browser)


def set_key(args: argparse.Namespace) -> None:
    api_keys.save(args.provider, getpass(f"Paste your {args.provider} API key (it stays hidden), then press Enter: "))
    print("Saved in Windows Credential Manager.")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        logs.start()
        args.run(args)
    except AppError as error:
        print(error, file=sys.stderr)
        return 1
    except Exception:
        log.exception("Unexpected error")
        print(f"Something went wrong inside the app. The details are in {logs.LOG_PATH}", file=sys.stderr)
        return 1
    return 0
