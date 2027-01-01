# epub-recommender

[![Status: In development](https://img.shields.io/badge/status-in%20development-blue)](docs/roadmap.md)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A personal book recommender for the books you already own.

Describe what you're in the mood for in plain English — *"dry sarcastic humor,
not a lot of politics, an easy read"* — and it recommends books from your own
library: EPUBs, cleaned copies, converted and Chirp audiobooks, and physical
books tracked in Libib. Each pick shows the cover, a description, and an honest
one-line reason. Series start at the right book. Already read it? One click
marks it and pulls in a new pick.

Runs locally on Windows as a Python app with a web page interface. A cloud LLM
writes each book's profile once and turns your request into filters, so it gets the
book details and the words you type. Your ratings, dates and reading status never
leave your PC. If you add a book that you read elsewhere, its title, author and
series are sent too, unless you untick that.

**Status:** in development. Most of v1 is built. See the [roadmap](docs/roadmap.md).

| | |
|---|---|
| **Home:** ask, and see what you're reading<br>![Home page: a box that asks "What are you in the mood for?", four example requests, a dragon on a pile of books, and two books in progress](docs/images/home.png) | **Picks:** how the request was understood, and why each book fits<br>![Picks for "a cozy fantasy with a lot of humor, an easy read": the request as chips that can be removed, and two books, each with a "Why this one" line, a movie-style rating and five scores](docs/images/picks.png) |
| **A book:** its profile, your copies and your reading<br>![Book page: a PG-13 rating with its reason, five scores, a profile in words, an audiobook and an ebook copy, and the reading status "Read, loved it"](docs/images/book.png) | **A series:** what you own, what's missing and what's next<br>![Series page: books 1, 2 and 4 with covers, an empty place for book 3, which is on the wish list, and book 2 suggested as the next one](docs/images/series.png) |

*All books in these pictures are made up. They come from the demo.*

## Try it

You need Windows and Python 3.11 (for a later version, change the number in the first command). Install the app first. Download or clone this repo, then run in its folder:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -e .
```

Then start the demo:

```powershell
.\run.bat demo
```

It opens the app in your browser with a small library of made-up books. It needs no books, settings or API key of your own.
The demo has no AI, so start from one of the example requests on Home. Press Exit when you're done, and everything it made is deleted.

## Why

With ~5,600 book files plus audiobooks and physical books, it's hard to remember
what you own — especially when choosing the next read. Existing tools either
recommend books you *don't* own (StoryGraph, Goodreads) or only find books
"similar to this one" (Calibre, BookSeerr). None handle mood-based requests
with negatives ("not too political"), start-at-the-right-book series logic,
or a library spread across folders, Libib, and shelves.

## Features

- **Mood search** with negatives, shown back to you as editable chips
- **Modes:** something new, or the next book in a series you started
- **Read it:** mark a pick as already read and get a new one in its place
- **"Why doesn't it fit?":** give a reason, and the next picks take it into account. Later searches do too, a little, unless you untick that. After “Life is too short” on any other page, “Say why” asks the same
- **Ratings:** what at least two books you rated have in common moves other books up or down a little
- **What the app has learned:** a page that shows it, with the books it came from, so you can take any of it back
- **Series logic:** the right book to start with, the next one to read, and the ones you're missing. One page shows all your series, sorted by what you can do next. For a series whose books can be read in any order, a switch lets every one of them come up. The description of a later book stays hidden until you ask for it
- **Versions and formats:** original, cleaned, dramatized; ebook, audio, physical
- **Careful cataloging:** messy filenames grouped into works, name and series aliases, controlled genres
- **Local-first and secure:** localhost only, API key in Windows Credential Manager
- **My reading:** every book you read or gave up on, to sort and filter, with dates and ratings you can correct. Books you read elsewhere, such as from a library, can be added
- **Your own lists:** books to read next (TBR), which come up more often, and a wish list
- **Daily picks:** three books on the start page, without asking
- **Corrections:** fix a book's details and ratings, and yours win. The app can then rename the files to match, after showing you every new name, and save a CSV that brings your corrections to Libib

Later: rereads, a page with all your series, taste model.
Details: [design](docs/design.md).

## Architecture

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

## Design highlights

- **Hybrid recommender:** deterministic filters and scoring, an optional LLM rerank (off by default), and a "why this" line built from the real scores, not invented by the model ([ADR-007](docs/adr/ADR-007-hybrid-recommendation-pipeline.md)).
- **LLM output treated as data:** one cached profile per book, schema-validated against controlled vocabularies and library appeal factors, on 0–3 scales anchored with real books ([ADR-006](docs/adr/ADR-006-llm-book-profiles.md)).
- **Library-science data model:** Work → Copy with stable IDs, so renames never lose history; series entry points and name aliases ([ADR-003](docs/adr/ADR-003-work-and-copy-model.md), [ADR-004](docs/adr/ADR-004-series-and-name-authority.md)).
- **Secure by design on localhost:** Host and Origin checks, a per-launch token header, CSP, and defensive file parsing ([ADR-008](docs/adr/ADR-008-local-server-security.md)).
- **Measured before designed:** the real library was profiled first ([data profile](docs/data-profile.md)), and v1 was cut after an independent design review.

## Development

For the tests and the style check, install the development tools too:

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
```

## Use it with your own books

Install the app as in [Try it](#try-it). Copy `config/config.example.toml` to `config/config.local.toml` and edit it, then double-click `run.bat` to open the app
in your browser. It can suggest books after a scan and once the AI has described them (`run.bat profiles`, below).

To load your books, or after adding some, run `run.bat scan`. It only reads your library and your Libib export (`export_path` in the settings), and lists anything it couldn't use in `data/problems.csv` and names that aren't standard in `data/naming_check.csv`.

The scan also writes `data/authors.csv`, with every author and the names that look alike. Open it in Excel to answer yes or no, or to type a
preferred name (for a pen name, the author's main name). `data/matches.csv` works the same way for titles that may be the same book, and `data/series.csv` for series: answer same, part or no, and type the series it's part of or the book to start with where you want to. Save and close the file, then scan again.

`run.bat numbers` shows how many books have an unknown place in their series. `run.bat numbers --send` looks them up on
[ISFDB](https://www.isfdb.org) and [Wikidata](https://www.wikidata.org), which sends them the titles and the authors' last names, and lists what it found in
`data/numbers.csv`. A number is only used after your yes. When copies of one book have different numbers, a scan puts each number in the same list, and the
book has no number until you say yes to one.

`run.bat descriptions` shows how many books have no description in their files or in Libib. `run.bat descriptions --send` looks up to 50 of them up on
[Open Library](https://openlibrary.org), which sends it the titles and the authors' last names. A description is saved in the app only, and only when the title
and the author are the same. Your book files and Libib aren't changed.

`run.bat lookup book`, `run.bat lookup author` and `run.bat lookup series`, each followed by a name or part of it, show everything the app
knows: copies, places in a series, reading history and the AI's profile. Add `--json` to use the answer in a script.
`run.bat lookup romance-pairing M/F` lists the books with that pairing according to their profiles, and `--csv` also writes the list to `data/romance_pairing.csv`.

`run.bat profiles` shows how many books the AI hasn't described yet and about what that costs. `run.bat profiles --send` makes the
profiles, and `--books 20` tries it on 20 books first. `--title "A Title"`, once or more, does only the books you name. It sends OpenAI the title, author, series, page count and description of each book, and
nothing about you. It stops before your monthly limit (`monthly_budget_usd` in the settings) is passed. You can stop it with Ctrl+C and run it
again later: finished books aren't paid for twice. It needs your API key, saved once with `run.bat set-key openai`.

The app backs up its database every day that you open it, and keeps the last 7 days. `run.bat restore` lists the backups and puts the one you choose back, after asking once more.
The database you have now is kept too, so you can change your mind. Press Exit in the app first, and run `run.bat scan` afterwards.

`run.bat learned` shows what the app has learned from your answers and ratings, as the page "What the app has learned" does. It changes nothing.

`run.bat export` saves your reading history, TBR list, wish list, corrections and answers as CSV files in a new folder in `data/export`. They stay on your PC.

## Documentation

| Document | What's in it |
|---|---|
| [Design](docs/design.md) | Goals, v1 scope, architecture, data model, quality attributes |
| [Architecture decisions](docs/adr/README.md) | 11 ADRs, one line each in the index |
| [Conventions](docs/conventions.md) | Coding and testing rules |
| [Data profile](docs/data-profile.md) | Measured facts about the real library |
| [Roadmap](docs/roadmap.md) | Milestones; work items are [GitHub issues](https://github.com/Jinniyah/epub-recommender/issues) |

## Related projects

- **epub-renamer** — normalizes ebook filenames to `Lastname, Firstname — Series #01 — Title.epub`
- **epub-to-audio** — rename → optional clean → audiobook pipeline
- **libib-tools** — scrapes digital libraries into Libib and reconciles Libib with files

## License

[MIT](LICENSE)
