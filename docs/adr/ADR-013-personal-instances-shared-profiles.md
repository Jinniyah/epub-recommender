# ADR-013: Personal Instances; Profiles Optionally Shared

**Status:** Accepted
**Date:** 2026-12-07

## Context
A family member shares the same library (via OneDrive) and wants the tool too. Multi-user accounts add significant complexity. Profiles describe books, not readers, so profiling the same books twice wastes money.

## Decision
Each person runs **their own instance** installed from GitHub, with their own database, reading history, turn-offs, and API key. **Book profiles** can be exported to a shared file (keyed by book identity, not path) and imported by the other instance. Profile corrections are shared only when the "share" box is checked. Precedence on import: your own correction > shared correction > raw LLM profile. Imported files are schema-validated, size-capped, and treated as untrusted.

## Consequences
- No auth or multi-user logic.
- One enrichment cost for the shared library.
- Requires clean config separation: example config committed, real config ignored.

## Alternatives Considered
- **Multi-user single install:** rejected (Q15).
- **Share the database via OneDrive:** rejected — SQLite on a sync service risks corruption (ADR-015).
