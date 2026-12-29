"""Command line entry point. Each stage (ingest, catalog, enrich, ...) becomes a subcommand here (ADR-001)."""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from importlib.metadata import version


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="epub-recommender", description="Recommends books you already own.")
    parser.add_argument("--version", action="version", version=version("epub-recommender"))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
