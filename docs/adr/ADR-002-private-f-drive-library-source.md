# ADR-002: Private F: Drive Copy as the Library Source

**Status:** Accepted
**Date:** 2026-12-07

## Context
The library exists twice: a shared OneDrive copy (also used by a family member) and her private copy on `F:\! OneDrive Backup`. OneDrive Files On-Demand would download every file on the first scan, and syncing a live database through OneDrive risks corruption.

## Decision
The app reads from `F:\! OneDrive Backup`. Sources are configured per folder (type, role, priority). `! eBooks, Software` is excluded — it isn't reading material. The app treats the library as **read-only**: it never renames, moves, or deletes book files (renaming belongs to epub-renamer / epub-to-audio).

Initial sources: `! eBooks, JM Repo`, `! eBooks Kobo, JM Repo`, `! eBooks Nook, JM Repo`, `! eBooks, Family Repo`, `! eBooks, Cleaned` (role: cleaned), `! aBooks AI` (role: audio output), `! aBooks Chirp, JM Repo` (audiobooks).

## Consequences
- Fast local scans; no cloud download on first run.
- Anything shared with the second user is keyed by book identity, never by path, since their paths differ (ADR-013).
- New folders are added through the sources screen/config, not code.

## Alternatives Considered
- **OneDrive copy:** rejected — Files On-Demand downloads, slower scans, and the private copy is Jennifer's authoritative library.
