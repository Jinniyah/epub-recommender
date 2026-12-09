# ADR-003: Stable Work IDs; Identity Key Is a Matching Attribute

**Status:** Accepted — model detail in ADR-016
**Date:** 2026-12-07

## Context
The naming convention (`Lastname, Firstname — Series #01 — Title`) gives a natural identity key. But the key changes whenever the renamer fixes a typo, a series number, or a pen name — and anything keyed on it (reading history, corrections, feedback) would be orphaned.

## Decision
Every Work gets a **stable internal ID**. Author + series + number + title is stored as a matching attribute used to find the Work, never as its key. Copies (files, Libib entries, physical books) link to a Work by ID. Manual merge/split decisions are stored and survive re-scans. If external IDs are ever added (ADR-018, gated), they're stored alongside and preferred for matching.

## Consequences
- Renames, moves, and metadata fixes never lose history.
- Requires a matcher with confidence scores and a review step for uncertain matches (CAT-5).
- Shared exports for the second user use the matching key, resolved to their own IDs on import.

## Alternatives Considered
- **Identity key as primary key:** rejected — one renamer fix orphans reading history.
- **File path as key:** rejected — paths change and differ between machines.
