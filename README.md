# epub-recommender

[![Status: Planning](https://img.shields.io/badge/status-planning-lightgrey)](docs/backlog.md)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A personal book recommender for the books you already own.

Describe what you're in the mood for in plain English — *"dry sarcastic humor,
not a lot of politics, an easy read"* — and it recommends books from your own
library: EPUBs, cleaned copies, converted and Chirp audiobooks, and physical
books tracked in Libib. Each pick shows the cover, a description, and an honest
one-line reason. Series start at the right book. Already read it? One click
marks it and pulls in a new pick.

Runs locally on Windows as a Python app with a web page interface. Book
profiles are generated once by a cloud LLM and cached; your reading history
never leaves your PC.

**Status:** planning. Requirements, backlog, and architecture decisions are
in place and independently reviewed; no code yet. See [`docs/backlog.md`](docs/backlog.md).

---

## Why

With ~5,600 book files plus audiobooks and physical books, it's hard to remember
what you own — especially when choosing the next read. Existing tools either
recommend books you *don't* own (StoryGraph, Goodreads) or only find books
"similar to this one" (Calibre, BookSeerr). None handle mood-based requests
with negatives ("not too political"), start-at-the-right-book series logic,
or a library spread across folders, Libib, and shelves.

## Planned features (highlights)

- **Mood search** with negatives, shown back to you as editable chips
- **Modes:** something new · continue a series (reread later)
- **Read it:** mark a pick as already read and get a new one in its place
- **Series logic:** entry points for series and sub-series
- **Versions and formats:** original, cleaned, dramatized; ebook, audio, physical
- **Careful cataloging:** messy filenames grouped into works, name and series aliases, controlled genres
- **Local-first and secure:** localhost only, API key in Windows Credential Manager

Later: daily picks, series shelf and recaps, reading-history screens, taste model, books read elsewhere.
Full list: [`docs/requirements-design.md`](docs/requirements-design.md).

## Architecture (planned)

```
  F:\ library folders ─┐
  Libib export (CSV) ──┼─► ingest ─► catalog ─► enrich ─► recommend ─► web UI (localhost)
  epub-to-audio output ┘                │          │           │             │
                                        └──────────┴──── SQLite (local) ◄────┘
                                                     cloud LLM
```

Each stage runs from the command line; the web UI calls the same functions.
Reusable code (naming parser, normalization, matcher, safe reader, LLM client) lives
in `src/.../common/` and will be extracted into a package shared with sibling tools.

## Documentation

| Document | What's in it |
|---|---|
| [Backlog](docs/backlog.md) | Open work in build order, sprint by sprint |
| [Requirements & design](docs/requirements-design.md) | Goals, user stories, FR/NFR, data model |
| [Conventions](docs/conventions.md) | Coding and testing rules by area |
| [ADR index](docs/adr/README.md) | Architecture decisions, one line each |
| [Data profile](docs/data-profile.md) | Measured facts about the real library and Libib export |
| [Open questions](docs/open-questions.md) | Decisions still to make |
| [Changelog](docs/backlog_completed.md) | Completed work and sprint log |
| [Brainstorm record](docs/brainstorm/2026-12-07-brainstorm-and-reviews.md) | How requirements were gathered and reviewed |
| [Evidence](docs/evidence/) | Portfolio evidence checklist |

## Related projects

- **epub-renamer** — normalizes ebook filenames to `Lastname, Firstname — Series #01 — Title.epub`
- **epub-to-audio** — rename → optional clean → audiobook pipeline
- **libib-tools** — scrapes digital libraries into Libib and reconciles Libib with files

## License

[MIT](LICENSE)
