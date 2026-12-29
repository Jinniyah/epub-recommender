"""Command line entry point. Each stage (ingest, catalog, enrich, ...) becomes a subcommand here (ADR-001)."""
from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from getpass import getpass
from importlib.metadata import version

from . import api_keys, logs
from .config import PROVIDERS
from .errors import AppError

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="epub-recommender", description="Recommends books you already own.")
    parser.add_argument("--version", action="version", version=version("epub-recommender"))
    commands = parser.add_subparsers(title="commands")
    key = commands.add_parser("set-key", help="save your AI provider's API key in Windows Credential Manager")
    key.add_argument("provider", choices=PROVIDERS)
    key.set_defaults(run=set_key)
    return parser


def set_key(args: argparse.Namespace) -> None:
    api_keys.save(args.provider, getpass(f"Paste your {args.provider} API key (it stays hidden), then press Enter: "))
    print("Saved in Windows Credential Manager.")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "run"):
        parser.print_help()
        return 0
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
