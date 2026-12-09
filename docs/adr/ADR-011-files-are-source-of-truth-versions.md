# ADR-011: Files on Disk Are the Source of Truth for Copies

**Status:** Accepted — model detail in ADR-016
**Date:** 2026-12-07

## Context
The same book can exist as an original EPUB, a cleaned EPUB, an AI-converted audiobook from epub-to-audio, a Chirp audiobook, and a physical copy. epub-to-audio keeps a processing log, but logs go stale when files move or runs repeat.

## Decision
Copies and their version columns are determined from **what is actually on disk** (and the Libib export for physical copies). A match in the Cleaned folder → a Copy with `version_kind = cleaned`; a match in `! aBooks AI` → an audio Copy with `derived_from_copy_id` when the source is known. The epub-to-audio log is only a hint. Inferred values record their `source`. All copies of a work share its profile.

## Consequences
- Accurate without depending on another tool's bookkeeping.
- Which copy an AI audiobook came from may be unknown unless audio tags or the log say so (Q19).
- Enables "prefer cleaned" requests.

## Alternatives Considered
- **Trust the pipeline log:** rejected — stale after moves, deletes, and reruns.
