# ADR-004: Series Entry Points and Light Name Authority

**Status:** Accepted · **Date:** 2026-12-11

## Context
"Start at book #1" fails for large universes with sub-series, eras, and prequels. Series and author names vary ("Le Guin" / "LeGuin" / "Guin, Ursula K Le"), pen names exist, and about 700 files have an unknown series position (`#ZZ`). Some short-story collections are numbered as series entries. External authority sources (ISFDB, Open Library, Wikidata) could help but cost maintenance.

## Decision
- **People and series** have a preferred name plus an **alias list**, seeded from the data and editable as CSV. Pen names are aliases. Look-alike names are only suggested; a person answers yes or no, and a no is remembered. Fuzzy title matching happens only within one author.
- **Series** have an optional **parent** (universe → sub-series), one position per Work, and hand-maintained **entry-point overrides** for the few hard universes. The reader can say that a series can be read **in any order**, such as a publisher's line of separate stories: then every owned book of it can be suggested, one at a time, and no missing book holds the reader up.
- `data/series.csv` asks whether similar series are the same, or one is part of the other. A series is found by name **and author**, because two authors can use one name. A reading-order prefix (`AB01 - `) is kept beside the published number, and places a book that is in a universe but in none of its series.
- **Start rule:** the override if one exists; otherwise the **lowest-numbered novel** (a #0.5 prequel comes first). Collections and anthologies are never a start. `#ZZ` is never #01; positions are filled from Libib and filenames, with the `source` recorded. When the copies of one book disagree about the number, it is unknown until the reader says yes to one of them in `data/numbers.csv`. A number, or "not sure", that the reader sets in the app goes before all of these.
- **External authority is a thin suggestion lookup** (ADR-011): Wikidata and ISFDB, cached and rate-limited, fill missing positions as suggestions with `source` = authority, reviewed before use. Filenames and Libib fill only about a quarter of `#ZZ` positions; the lookup roughly doubles that. Sub-series names that disagree go to review, never auto-fill.
- Multiple reading orders (publication vs. chronological) are deferred until overrides prove insufficient.

## Consequences
- Correct starts for the hard series without a multi-order model.
- Simple, inspectable name handling; external data used only for positions, never trusted blindly.
- A misclassified collection could become a start; an override fixes it.

## Alternatives considered
- **Flat series only:** wrong for several of the largest series.
- **Full authority control or multi-order model in v1:** more than the data needs today.
- **LLM-only normalization:** inconsistent for structure.
