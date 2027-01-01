"""Command line entry point. Each stage (ingest, catalog, enrich, ...) becomes a subcommand here (ADR-001)."""
from __future__ import annotations

import argparse
import json
import logging
import sqlite3
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime
from getpass import getpass
from importlib.metadata import version

from . import (
    api_keys,
    config,
    db,
    demo,
    descriptions,
    details,
    enrich,
    export,
    ingest,
    learned,
    logs,
    lookup,
    matches,
    naming_check,
    people,
    profiles,
    renames,
    reports,
    restore,
    series,
    series_numbers,
    server,
    spending,
)
from .common import llm
from .errors import AppError

log = logging.getLogger(__name__)

MOST_HITS = 20
MOST_LOOKUPS = 50  # Open Library asks apps not to look up hundreds of books one by one
PAIRINGS = (*profiles.PAIRINGS, "none")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="epub-recommender", description="Recommends books you already own.")
    parser.add_argument("--version", action="version", version=version("epub-recommender"))
    parser.set_defaults(run=serve, no_browser=False)  # what run.bat does when it's double-clicked
    commands = parser.add_subparsers(title="commands")
    start = commands.add_parser("serve", help="open the recommender in your browser (the default)")
    start.add_argument("--no-browser", action="store_true", help="only print the address")
    trial = commands.add_parser("demo", help="try the app with made-up books. Nothing of yours is read or changed")
    trial.add_argument("--no-browser", action="store_true", help="only print the address")
    trial.set_defaults(run=run_demo)
    books = commands.add_parser("scan", help="find new, changed and missing books in your library folders")
    books.set_defaults(run=scan)
    numbers = commands.add_parser("numbers", help="look up unknown series numbers on ISFDB and Wikidata")
    numbers.add_argument("--send", action="store_true", help="really look them up. Without this, only say what would be sent")
    numbers.set_defaults(run=look_up_numbers)
    blurbs = commands.add_parser("descriptions", help="look up missing book descriptions on Open Library")
    blurbs.add_argument("--send", action="store_true", help="really look them up. Without this, only say what would be sent")
    blurbs.add_argument("--books", type=_count, metavar="N", default=MOST_LOOKUPS,
                        help=f"at most this many, up to {MOST_LOOKUPS}. Open Library doesn't want more in one go")
    blurbs.set_defaults(run=look_up_descriptions)
    find = commands.add_parser("lookup", help="show everything the app knows about a book, an author or a series")
    kinds = find.add_subparsers(title="what to look up", dest="kind", required=True)
    for kind in lookup.KINDS:
        words = kinds.add_parser(kind, help=f"find {'an' if kind == 'author' else 'a'} {kind} by name, or by part of it")
        words.add_argument("text", nargs="+")
        words.add_argument("--pick", type=_count, metavar="N", help="which one, when there are several")
        words.add_argument("--json", action="store_true", help="for use in a script")
    pairs = kinds.add_parser("romance-pairing", help="list the books you own with this romance pairing")
    pairs.add_argument("pairing", type=_pairing, metavar="TYPE", help=f"one of: {', '.join(PAIRINGS)}")
    pairs.add_argument("--csv", action="store_true", help=f"also write the list to {lookup.PAIRING_FILE}, beside the database")
    pairs.add_argument("--json", action="store_true", help="for use in a script")
    find.set_defaults(run=look_up)
    pairs.set_defaults(run=list_pairing)
    describe = commands.add_parser("profiles", help="have the AI describe your books, so they can be matched to a mood")
    describe.add_argument("--send", action="store_true", help="really ask, which costs money. Without this, only say how much")
    which = describe.add_mutually_exclusive_group()
    which.add_argument("--books", type=_count, metavar="N", help="only this many, to try it out")
    which.add_argument("--title", action="append", metavar="TITLE",
                       help="only the book with exactly this title. Can be used more than once")
    describe.set_defaults(run=make_profiles)
    back = commands.add_parser("restore", help="go back to an earlier backup of your reading history, lists and corrections")
    back.set_defaults(run=restore_backup)
    own = commands.add_parser("export", help="save your reading history, lists, corrections and answers as CSV files")
    own.set_defaults(run=export_data)
    taught = commands.add_parser("learned", help="show what the app has learned from your answers and ratings")
    taught.set_defaults(run=show_learned)
    key = commands.add_parser("set-key", help="save your AI provider's API key in Windows Credential Manager")
    key.add_argument("provider", choices=config.PROVIDERS)
    key.set_defaults(run=set_key)
    return parser


def _pairing(text: str) -> str:
    known = {pairing.casefold(): pairing for pairing in PAIRINGS}
    if text.casefold() not in known:
        raise argparse.ArgumentTypeError(f"must be one of: {', '.join(PAIRINGS)}")
    return known[text.casefold()]


def _count(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError("must be a whole number above 0")
    return int(text)


def serve(args: argparse.Namespace) -> None:
    settings = config.load()
    db.prepare(db.DATABASE_PATH, settings.app.backups_to_keep)
    server.serve(settings, db.DATABASE_PATH, open_browser=not args.no_browser)


def run_demo(args: argparse.Namespace) -> None:
    demo.run(open_browser=not args.no_browser)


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
        print(f"{result.number_questions} books have a series number to check."
              f" Answer yes or no in {lists / series_numbers.FILE}, then scan again.")
    problems = [{"File": problem.path, "Problem": problem.message} for problem in result.problems]
    _report("problems", "problems.csv", ("File", "Problem"), problems)
    _report("names that aren't standard", "naming_check.csv", naming_check.COLUMNS, result.names)


def look_up_numbers(args: argparse.Namespace) -> None:
    db.prepare(db.DATABASE_PATH, config.load().app.backups_to_keep)
    path = db.DATABASE_PATH.with_name(series_numbers.FILE)
    with closing(db.connect(db.DATABASE_PATH)) as con:
        services = series_numbers.ask_services()
        for service in services:
            questions = series_numbers.pending(con, service)
            print(f"{service}: {len(questions)} titles, by authors with {len({q.last_name for q in questions})} last names.")
        if not args.send:
            print("Nothing was sent. To look them up, run this again with --send.")
            return
        series_numbers.apply_edits(con, path)  # so answers that weren't scanned yet aren't lost
        try:
            series_numbers.run(con, services, _show_numbers)
        finally:
            waiting = series_numbers.update_list(con, path)
    print(f"{waiting} books have a suggested number."
          + (f" Answer yes or no in {path}, then scan." if waiting else ""))


def look_up_descriptions(args: argparse.Namespace) -> None:
    db.prepare(db.DATABASE_PATH, config.load().app.backups_to_keep)
    with closing(db.connect(db.DATABASE_PATH)) as con:
        waiting = descriptions.pending(con)
        books = waiting[:min(args.books, MOST_LOOKUPS)]
        print(f"{len(waiting)} books have no description and weren't looked up yet.")
        if not args.send:
            print(f"Nothing was sent. To send the titles and the authors' last names of {len(books)} of them to Open Library, "
                  "run this again with --send.")
            return
        found = descriptions.look_up(con, books, descriptions.service(), _show_numbers)
    print(f"{found} descriptions found.")


def look_up(args: argparse.Namespace) -> None:
    kind, text = lookup.KINDS[args.kind], " ".join(args.text)
    with closing(_open_to_read()) as con:
        hits = kind.find(con, text)
        if not hits:
            raise AppError(f"No {args.kind} found with \"{text}\" in the name.")
        if args.pick and args.pick > len(hits):
            raise AppError(f"There are only {len(hits)} to pick from.")
        if len(hits) == 1 or args.pick:
            facts = kind.gather(con, hits[(args.pick or 1) - 1].id)
            _show([json.dumps(facts, indent=2)] if args.json else kind.lines(facts))
        elif args.json:
            _show([json.dumps([asdict(hit) for hit in hits], indent=2)])
        else:
            _show([f"{len(hits)} found. Run this again with --pick and a number, or with more of the name.",
                   *(f"{number:>3}. {hit.name}" for number, hit in enumerate(hits[:MOST_HITS], start=1)),
                   *([f"     and {len(hits) - MOST_HITS} more"] if len(hits) > MOST_HITS else [])])


def list_pairing(args: argparse.Namespace) -> None:
    with closing(_open_to_read()) as con:
        books, waiting = lookup.with_pairing(con, args.pairing), lookup.without_profile(con)
    if args.json:
        _show([json.dumps(books, indent=2)])
    else:
        _show([*lookup.pairing_lines(books), f"{len(books)} books with romance pairing: {args.pairing}."])
    path = db.DATABASE_PATH.with_name(lookup.PAIRING_FILE)
    if args.csv:
        reports.write(path, lookup.PAIRING_COLUMNS, lookup.pairing_rows(books))
    if not args.json:
        _show([f"{waiting} books have no profile yet, so they can't be in this list."] * bool(waiting)
              + [f"The list is in {path}"] * args.csv)


def _open_to_read() -> sqlite3.Connection:
    """Without a backup, unless the database has to be brought up to date first."""
    sys.stdout.reconfigure(errors="replace")  # titles can have letters that a redirected output can't write
    if not db.is_current(db.DATABASE_PATH):
        db.prepare(db.DATABASE_PATH, config.load().app.backups_to_keep)
    con = db.connect(db.DATABASE_PATH)
    con.execute("PRAGMA query_only = ON")
    return con


def _show(texts: Sequence[str]) -> None:
    """Without control characters: names and AI answers are untrusted, and those can change what a terminal shows."""
    for line in "\n".join(texts).split("\n"):
        print("".join(char if char.isprintable() else " " for char in line))


def make_profiles(args: argparse.Namespace) -> None:
    settings = config.load()
    ai = settings.llm
    model = spending.model_for(ai)
    db.prepare(db.DATABASE_PATH, settings.app.backups_to_keep)
    with closing(db.connect(db.DATABASE_PATH)) as con:
        waiting = enrich.pending(con)
        books = enrich.named(con, waiting, args.title) if args.title else waiting[:args.books]
        print(f"{len(waiting)} books have no profile yet.")
        print(f"Asking {ai.model} about {len(books)} of them costs about ${enrich.estimate(books, ai):.2f}.")
        print(f"This month's limit is ${ai.monthly_budget_usd:.2f}, and ${spending.this_month(con):.2f} of it is used.")
        if not args.send:
            print("Nothing was sent. To make the profiles, run this again with --send.")
            return
        if not books:
            return
        provider = llm.connect(ai.provider, api_keys.get(ai.provider), ai.model, **model.options)
        before = spending.this_month(con)
        try:
            failed = enrich.run(con, books, lambda details: llm.ask(provider, profiles.PROMPT, details, profiles.SCHEMA),
                                ai, _show_profiles)
        finally:
            print(f"\nThis run cost at most ${spending.this_month(con) - before:.4f}.")
    print(f"{len(books) - failed} profiles made." + (f" {failed} books got no usable answer. Run it again to retry them."
                                                    if failed else ""))


def _show_profiles(done: int, total: int) -> None:
    print(f"\rProfiles: {done} of {total}", end="", flush=True)


def _show_numbers(service: str, done: int, total: int) -> None:
    print(f"\r{service}: {done} of {total}", end="\n" if done == total else "", flush=True)


def _show_progress(done: int, total: int) -> None:
    print(f"\rReading covers and blurbs: {done} of {total}", end="\n" if done == total else "", flush=True)


def _report(what: str, file: str, columns: Sequence[str], rows: list[dict[str, str]]) -> None:
    path = db.DATABASE_PATH.with_name(file)
    reports.write(path, columns, rows)
    print(f"{len(rows)} {what}." + (f" They are listed in {path}" if rows else ""))


def restore_backup(args: argparse.Namespace) -> None:
    """Without the usual backup first: that could push out the one the reader wants."""
    found = restore.backups(db.DATABASE_PATH)
    if not found:
        raise AppError("There are no backups yet. The app makes one every day that you open it.")
    for number, backup in enumerate(found, 1):
        print(f"{number:>3}. {backup.made:%Y-%m-%d %H:%M}  {backup.inside}  ({backup.path.name})")
    chosen = _answer("\nWhich one do you want back? Type its number, or only press Enter to stop: ")
    if not chosen:
        print("Nothing was changed.")
        return
    if not chosen.isdecimal() or not 1 <= int(chosen) <= len(found):
        raise AppError(f"Type a number from 1 to {len(found)}. Nothing was changed.")
    backup = found[int(chosen) - 1]
    print(f"\nYour history, lists and corrections go back to {backup.made:%Y-%m-%d %H:%M}. What you changed in the app since "
          "then is no longer "
          "there, but it is kept in a backup of its own. Your book files don't change.")
    if _answer("Type yes to go on: ").casefold() != "yes":
        print("Nothing was changed.")
        return
    done = restore.restore(db.DATABASE_PATH, backup.path)
    print("Done. Now run: run.bat scan")
    if done.before and not done.damaged:
        print(f"To go back to how it was, run this again and choose {done.before.name}.")
    if done.damaged:
        print(f"The database that was there is damaged. Its remains are kept as {done.before}. Files that the app renamed after the backup"
              f" aren't in its list of old names any more, so first make a copy of "
              f"{db.DATABASE_PATH.with_name(renames.FILE)} if you still need that.")
    elif done.forgotten:
        print(f"The list of old names has lost {done.forgotten} that the backup doesn't know about. "
              f"If you still need them, first make a copy of {db.DATABASE_PATH.with_name(renames.FILE)}.")


def _answer(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:  # nobody is there to answer
        return ""


def export_data(args: argparse.Namespace) -> None:
    folder = db.DATABASE_PATH.parent / "export" / f"{datetime.now():%Y%m%d-%H%M%S}"
    with closing(_open_to_read()) as con:
        counts = export.save(con, folder)
    for name, rows in counts.items():
        print(f"{rows:>6,} rows in {name}")
    print(f"They are in {folder}\nNothing was sent anywhere. These files are personal, so think before you share them.")


def show_learned(args: argparse.Namespace) -> None:
    settings = config.load()
    with closing(_open_to_read()) as con:
        _show(learned.told(con, date.today(), lookup.current_profiles(con), settings.preferences, str(config.CONFIG_PATH)))


def set_key(args: argparse.Namespace) -> None:
    api_keys.save(args.provider, getpass(f"Paste your {args.provider} API key (it stays hidden), then press Enter: "))
    print("Saved in Windows Credential Manager.")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.run is not run_demo:  # the demo has its own log, in its temporary folder
            logs.start()
        args.run(args)
    except AppError as error:
        print(error, file=sys.stderr)
        return 1
    except Exception:
        log.exception("Unexpected error")  # without a log file, this goes to the screen
        print("Something went wrong inside the app." + ("" if args.run is run_demo else f" The details are in {logs.LOG_PATH}"),
              file=sys.stderr)
        return 1
    return 0
