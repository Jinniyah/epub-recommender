# ADR-005: The App Is the Master of Reading History; Libib Is a Seed

**Status:** Accepted
**Date:** 2026-12-07

## Context
Libib holds status, dates, and ratings, but Jennifer doesn't keep it up to date (34 statuses for 3,463 items). Libib has no public write API. Tracking is most likely to happen at the moment of choosing a book — inside this app.

## Decision
On first run, reading events are **seeded from the Libib export** (Libib "Abandoned" maps to "Didn't finish"). After that, the app is the source of truth. An optional "Generate Libib update CSV" export keeps Libib current as a side effect. Tracking is built into normal use: Start reading, Read it, a nudge on the next visit, offers to mark earlier series books read.

## Consequences
- Accurate history without maintaining two systems.
- The database now holds irreplaceable data, so backup and restore are required in v1 (TRK-3); the Libib CSV export doubles as a backup.
- Libib may lag unless the export is run.

## Alternatives Considered
- **Libib as master (read-only import):** rejected — Libib isn't kept current, so recommendations would be wrong.
- **Goodreads/StoryGraph import:** dropped — not used; Libib is the system of record for ownership.
