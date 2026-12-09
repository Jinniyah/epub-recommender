# ADR-023: Simplify v1 After Independent Design Review

**Status:** Accepted
**Date:** 2026-12-08
**Amends:** ADR-006, 010, 015, 016, 017, 018, 020, 021, 022

## Context
An independent review (fresh Opus 5.5 session, docs only) found the plan sound but too large: about a third of v1 built library-grade infrastructure or support for data that wouldn't exist until after v1. The owner's goal is easy-to-maintain code that satisfies the requirements, with minimal rework. Guiding rule adopted: **build the data model for future features now; defer the features.**

## Decision
- **Shared code stays in-repo** (`src/.../common/`, never imports app code, enforced by a test) and is extracted into a package at INT-3, when another tool adopts it.
- **v1 scope:** Jennifer's collection (main, Kobo, Nook, Cleaned, AI audio, Chirp folder) + Libib physical copies (no covers/filter/shelf yet). Deferred: second collection, Libib-only Audible, Open in Audible/Chirp.
- **Schema ready, features later:** `collection` column on Copy from day one; Works may have zero copies.
- **Version = columns on Copy** (`version_kind`, `derived_from_copy_id`), not a table.
- **Authority, light:** people and series get preferred names + alias lists (CSV-editable; pen names are aliases); series get one position, an optional parent, and entry-point overrides. External sources, multiple orders, contribution roles: deferred; external sources gated on SPK-3.
- **Fewer tables:** Impression + Feedback → EventLog; no Job table; provenance = a `source` column; Aggregate, Override, Loan, WantToOwn added with their features.
- **v1 recommender:** filters → query match + config preferences → LLM rerank → post-processing. Taste model, reread mode, and scoring extras after v1, using the EventLog collected from day one.
- **Lighter foundation:** numbered `.sql` migrations with `PRAGMA user_version`; startup backups via the SQLite backup API; fixtures built per ticket; Origin check + launch-token header instead of separate CSRF tokens; idle shutdown, single instance, dark mode, shortcuts deferred.
- **Kept:** 80% coverage gate, with rules that tests protect real behavior (conventions.md).
- Spikes decide remaining cuts (SPK-2, CAT-3/PKG-8, CAT-5 form).

## Consequences
- v1: 54 tickets + 3 gated, each smaller in scope; nothing removed is hard to add later.
- The only hard-to-reverse choice (version as columns) is made before DATA-1.

## Alternatives Considered
- **Keep the full plan:** rejected — slower to a usable app and more code to maintain.
- **Defer the second collection/physical with no schema support:** rejected — would force migrations later.
