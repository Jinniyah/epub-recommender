"""Command line entry point. Each stage (ingest, catalog, enrich, ...) becomes a subcommand here (ADR-001)."""
from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from getpass import getpass
from importlib.metadata import version
from pathlib import Path

from . import api_keys, config, db, details, libib, logs, naming_check, scanner, server
from .errors import AppError

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="epub-recommender", description="Recommends books you already own.")
    parser.add_argument("--version", action="version", version=version("epub-recommender"))
    parser.set_defaults(run=serve, no_browser=False)  # what run.bat does when it's double-clicked
    commands = parser.add_subparsers(title="commands")
    start = commands.add_parser("serve", help="open the recommender in your browser (the default)")
    start.add_argument("--no-browser", action="store_true", help="only print the address")
    books = commands.add_parser("scan", help="find new, changed and missing books in your library folders")
    books.set_defaults(run=scan)
    key = commands.add_parser("set-key", help="save your AI provider's API key in Windows Credential Manager")
    key.add_argument("provider", choices=config.PROVIDERS)
    key.set_defaults(run=set_key)
    return parser


def serve(args: argparse.Namespace) -> None:
    app = config.load().app
    db.prepare(db.DATABASE_PATH, app.backups_to_keep)
    server.serve(app.port, open_browser=not args.no_browser)


def scan(args: argparse.Namespace) -> None:
    settings = config.load()
    db.prepare(db.DATABASE_PATH, settings.app.backups_to_keep)
    print("Looking through your library folders...")
    with closing(db.connect(db.DATABASE_PATH)) as con:
        result = scanner.scan(con, settings.library, settings.sources)
        names = naming_check.check(con, Path(settings.library.root))
        unread = details.read_all(con, Path(settings.library.root), details.COVERS, progress=lambda done, total: print(
            f"\rReading covers and blurbs: {done} of {total}", end="\n" if done == total else "", flush=True))
        shelf = _import_libib(con, settings.libib, result.problems)
    print(f"{result.added} new, {result.changed} changed, {result.moved} moved, {result.missing} missing.")
    if shelf:
        print(f"Libib: {shelf.rows} rows, {shelf.present} physical books and {shelf.withdrawn} withdrawn ones"
              + (f", {shelf.missing} no longer listed." if shelf.missing else "."))
    if result.unfinished:
        print(f"{result.unfinished} may still be copying. Scan again in a few minutes to add them.")
    problems = [{"File": problem.path, "Problem": problem.message} for problem in dict.fromkeys(result.problems + unread)]  # one bad file can be found twice
    for what, file, columns, rows in (("problems", "problems.csv", ("File", "Problem"), problems),
                                      ("names that aren't standard", "naming_check.csv", naming_check.COLUMNS, names)):
        report = db.DATABASE_PATH.with_name(file)
        scanner.write_report(report, columns, rows)
        print(f"{len(rows)} {what}." + (f" They are listed in {report}" if rows else ""))


def _import_libib(con: sqlite3.Connection, settings: config.Libib,
                  problems: list[scanner.Problem]) -> libib.Result | None:
    """A bad export is only a problem to report: it doesn't undo the scan."""
    if not settings.export_path:
        return None
    try:
        return libib.import_export(con, settings)
    except AppError as error:
        print(error)
        problems.append(scanner.Problem(settings.export_path, str(error)))
        return None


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
