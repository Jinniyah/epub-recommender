# ADR-017: Series Parents and Entry Points

**Status:** Accepted — v1 scope per ADR-023
**Date:** 2026-12-07 (amended 2026-12-08: v1 scope; Q11 start rule; collections excluded from the start)

## Context
"Start at book #1" fails for universes like Valdemar (sub-series, universe order V01–V40), Discworld (readers start a sub-series), and Mistborn (two eras). Series names vary ("Heralds of Valdemar" vs. "The Heralds of Valdemar"). About 700 files have an unknown position (`#ZZ`, confirmed by Q24 to always mean "in a series, position unknown"). Some short-story collections are numbered as series entries.

## Decision (v1)
- Series: preferred name + aliases; optional **parent** (universe → sub-series); one position per work; **entry-point overrides** for the few hard universes.
- Default start: the entry point of the most specific sub-series, if there is an override. Otherwise the **lowest-numbered position**, so a #0.5 prequel comes before #01 (Q11).
- **Collections and anthologies are never the start of a series**, even at #00. The collection rule (Q14: only when asked) wins over lowest-number-first; the start is the lowest-numbered novel.
- `#ZZ` is never #01, and never the start of a series. It's filled from Libib and filenames, with the `source` recorded.

## Later (SER-6, only if overrides prove insufficient)
- Multiple reading orders (publication, chronological) with an order switcher.

## Consequences
- Correct starts for the hard universes without a multi-order model.
- A small, hand-maintained override list. It is also the way to skip a prequel that's better read later.
- Series start depends on the profile's work type (PRF-1), so a collection that's misclassified as a novel could become a start. An override fixes it.

## Alternatives Considered
- **Flat series only:** rejected — wrong for several of the largest series.
- **Full multi-order model in v1:** deferred (ADR-023) — more than the data needs today.
- **Always start at #01, prequels as a note (Q11):** rejected by Jennifer — lowest number first.
