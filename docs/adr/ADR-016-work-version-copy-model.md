# ADR-016: Work and Copy, with Version as Copy Columns

**Status:** Accepted — amended by ADR-023 (version is columns, not a table)
**Date:** 2026-12-07 (amended 2026-12-08: no cleaning levels)

## Context
Some copies differ in content, not just format: cleaned (profanity removed), dramatized adaptations, possibly abridged audio. Libraries model this as work → expression → manifestation → item (FRBR / IFLA LRM). A separate Version table adds a join to almost every query in a one-person app.

## Decision
- **Work** — the story: stable ID, matching key, profile, reading history. May have zero copies (read elsewhere, ADR-022).
- **Copy** — a thing you have: EPUB file, audio folder, Chirp title, physical book. It carries the version as columns: `version_kind` (original, cleaned, dramatized, abridged, translated) and `derived_from_copy_id` (e.g., a cleaned EPUB or AI audiobook made from another copy). Also format, path or Libib ID, collection, narrator, condition, status (present / missing / withdrawn), and `source` for inferred fields.
- Omnibus handling: "Found in:" hints recorded in v1; an Aggregate entity is added only if needed.

## Consequences
- "Prefer cleaned" logic filters on `version_kind`. Only one cleaned version is tracked (Jennifer, 2026-12-08); extra-cleaned duplicates are skipped by config.
- A dramatized audiobook is never presented as the novel.
- If versions ever need their own attributes, promoting the columns to a table is a migration — accepted risk.

## Alternatives Considered
- **Separate Version table:** dropped (ADR-023) — extra join for little gain at this scale.
- **Full four-level FRBR:** rejected — far more than a personal library needs.
