"""Command line entry point. Each stage (ingest, catalog, enrich, ...) becomes a subcommand here (ADR-001)."""
from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from contextlib import closing
from getpass import getpass
from importlib.metadata import version

from . import (
    api_keys,
    config,
    db,
    details,
    ingest,
    logs,
    lookup,
    matches,
    naming_check,
    people,
    reports,
    series,
    server,
)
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
    numbers = commands.add_parser("lookup", help="look up unknown series numbers on ISFDB and Wikidata")
    numbers.add_argument("--send", action="store_true", help="really look them up. Without this, only say what would be sent")
    numbers.set_defaults(run=look_up)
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
        lists = db.DATABASE_PATH.parent
        result = ingest.run(con, settings, details.COVERS, lists, _show_progress)
    books, shelf = result.books, result.libib
    if result.libib_error:
        print(result.libib_error)
    print(f"{books.added} new, {books.changed} changed, {books.moved} moved, {books.missing} missing.")
    if shelf:
        print(f"Libib: {shelf.rows} rows, {shelf.present} physical books and {shelf.withdrawn} withdrawn ones"
              + (f", {shelf.missing} no longer listed." if shelf.missing else "."))
    if books.unfinished:
        print(f"{books.unfinished} may still be copying. Scan again in a few minutes to add them.")
    print(f"That makes {result.works.works} different books from {result.works.copies} copies, {result.works.added} new.")
    print(f"{result.look_alikes} author names look like another one."
          + (f" Answer yes or no in {lists / people.FILE}, then scan again." if result.look_alikes else ""))
    print(f"{result.match_questions} titles may be the same book as another one."
          + (f" Answer yes or no in {lists / matches.FILE}, then scan again." if result.match_questions else ""))
    print(f"{result.series_questions} series may be the same as, or part of, another one."
          + (f" Answer in {lists / series.FILE}, then scan again." if result.series_questions else ""))
    if result.number_questions:
        print(f"{result.number_questions} books have a suggested series number."
              f" Answer yes or no in {lists / lookup.FILE}, then scan again.")
    problems = [{"File": problem.path, "Problem": problem.message} for problem in result.problems]
    _report("problems", "problems.csv", ("File", "Problem"), problems)
    _report("names that aren't standard", "naming_check.csv", naming_check.COLUMNS, result.names)


def look_up(args: argparse.Namespace) -> None:
    db.prepare(db.DATABASE_PATH, config.load().app.backups_to_keep)
    path = db.DATABASE_PATH.with_name(lookup.FILE)
    with closing(db.connect(db.DATABASE_PATH)) as con:
        services = lookup.ask_services()
        for service in services:
            questions = lookup.pending(con, service)
            print(f"{service}: {len(questions)} titles, by authors with {len({q.last_name for q in questions})} last names.")
        if not args.send:
            print("Nothing was sent. To look them up, run this again with --send.")
            return
        lookup.apply_edits(con, path)  # so answers that weren't scanned yet aren't lost
        try:
            lookup.run(con, services, _show_lookup)
        finally:
            waiting = lookup.update_list(con, path)
    print(f"{waiting} books have a suggested number."
          + (f" Answer yes or no in {path}, then scan." if waiting else ""))


def _show_lookup(service: str, done: int, total: int) -> None:
    print(f"\r{service}: {done} of {total}", end="\n" if done == total else "", flush=True)


def _show_progress(done: int, total: int) -> None:
    print(f"\rReading covers and blurbs: {done} of {total}", end="\n" if done == total else "", flush=True)


def _report(what: str, file: str, columns: Sequence[str], rows: list[dict[str, str]]) -> None:
    path = db.DATABASE_PATH.with_name(file)
    reports.write(path, columns, rows)
    print(f"{len(rows)} {what}." + (f" They are listed in {path}" if rows else ""))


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
