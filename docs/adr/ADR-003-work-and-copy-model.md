# ADR-003: Work → Copy Model with Stable IDs

**Status:** Accepted · **Date:** 2026-12-08

## Context
The same story can exist as an original EPUB, a cleaned EPUB, an AI audiobook, a purchased audiobook, and a physical book. Libraries model this as work → expression → manifestation → item (FRBR / IFLA LRM), which is far more than a personal library needs. The natural key (`Author — Series #NN — Title`) changes whenever the renamer fixes a typo, which would orphan reading history.

## Decision
- **Work** = the story. It has a **stable internal ID**; author + series + number + title is a *matching attribute*, never the key. Profiles and reading history attach to the Work. A Work may have **zero copies** (a book read elsewhere: it informs taste but is never recommended).
- **Copy** = a thing you have (file, audio folder, physical book). Version is **columns on Copy**, not a table: `version_kind` (original, cleaned, dramatized, abridged, translated) and `derived_from_copy_id`. Also format, path or Libib ID, `collection` (the store account it came from — a label, not an owner), narrator, condition, and status (present / missing / withdrawn).
- Copies are grouped by author (any co-author) and title. Copies with different known numbers in the same series stay separate Works until a person decides. When Works join, the one with reading history keeps its ID.
- Matching uses confidence scores; manual merge/split decisions are stored by author and title, read through the author's aliases, and survive re-scans (`data/matches.csv`).
- **Corrections** the reader makes in the app (title, authors, series, number, description, scores) are stored by Work, apart from what was scanned or profiled. An edit runs the same catalog steps as a scan, so the two always agree, and "Reset to default" only removes the correction. A corrected Work keeps its copies together, also if only some of their files have the new name. If a corrected title and author match another Work, the reader says whether they are one book, and the answer is kept by Work.
- **Schema ready, features later:** columns needed by post-v1 features (collection, zero-copy Works) exist from the first migration; their features do not.

## Consequences
- Renames, moves, and metadata fixes never lose history. One card per Work, whatever its copies.
- "Prefer cleaned" and "never present a dramatization as the novel" are simple column filters.
- Promoting version to its own table later is a migration — the one accepted risk, decided before the first schema.

## Alternatives considered
- **Natural key or file path as ID:** one rename orphans history; paths differ between machines.
- **Separate Version table / full FRBR:** an extra join on almost every query for little gain at this scale.
