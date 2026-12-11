# ADR-004: Series Entry Points and Light Name Authority

**Status:** Accepted · **Date:** 2026-12-08

## Context
"Start at book #1" fails for large universes with sub-series, eras, and prequels. Series and author names vary ("Le Guin" / "LeGuin" / "Guin, Ursula K Le"), pen names exist, and about 700 files have an unknown series position (`#ZZ`). Some short-story collections are numbered as series entries. External authority sources (ISFDB, Open Library, Wikidata) could help but cost maintenance.

## Decision
- **People and series** have a preferred name plus an **alias list**, seeded from the data and editable as CSV. Pen names are aliases. Fuzzy title matching happens only within one author.
- **Series** have an optional **parent** (universe → sub-series), one position per Work, and hand-maintained **entry-point overrides** for the few hard universes.
- **Start rule:** the override if one exists; otherwise the **lowest-numbered novel** (a #0.5 prequel comes first). Collections and anthologies are never a start. `#ZZ` is never #01; positions are filled from Libib and filenames, with the `source` recorded.
- **External authority sources are gated** on a spike: built only if Libib and filenames can't fill positions and series structure.
- Multiple reading orders (publication vs. chronological) are deferred until overrides prove insufficient.

## Consequences
- Correct starts for the hard series without a multi-order model.
- Simple, inspectable name handling; external data only if it earns its keep.
- A misclassified collection could become a start; an override fixes it.

## Alternatives considered
- **Flat series only:** wrong for several of the largest series.
- **Full authority control or multi-order model in v1:** more than the data needs today.
- **LLM-only normalization:** inconsistent for structure.
