# ADR-002: The Library on Disk Is the Source of Truth for Copies, and Only Renamed With an OK

**Status:** Accepted · **Date:** 2026-12-08, renaming added 2026-12-31

## Context
Books live in a private local copy of a cloud-synced library: several ebook folders (one per store account), a cleaned-copy folder, AI-generated audiobooks, purchased audiobooks, plus physical books tracked only in a Libib export. The cloud-synced copy would download every file on first scan. Sister tools keep processing logs, but logs go stale when files move or runs repeat. Libib lists some books with no file on disk: some permanently (physical), some temporarily, some already covered by folders.

## Decision
- The app scans the **local copy**, configured per source folder (type, role, layout, collection, skip rules). Scanning only reads.
- **One thing may change in the library: a name.** After the reader corrected a detail or accepted a looked-up series number, the app offers to rename that book's files to match. Every old and new name is shown first, and each book needs its own OK. The app never overwrites, moves, deletes, or changes the contents of a book file. For an audiobook only the folder gets a new name.
- Each rename is written down before the file is touched, so an interruption can be settled by looking at the disk, and every rename can be undone. `data/renamed_files.csv` lists old names, because a copy of the library elsewhere keeps files under them. Only `renames.py` does this. Names that never were standard still belong to epub-renamer.
- **Copies come from what is on disk** (and the Libib export for physical books). A file in the cleaned folder is a cleaned copy; a folder in the AI-audio source is an audio copy. Other tools' logs are hints only. Inferred values record their `source`.
- **Libib entries are included per tag** through config toggles. v1 includes physical books; tags already covered by folders are excluded. Every Libib row is still read for series hints and the reading-status seed.

## Consequences
- Fast local scans, accurate copies, no dependency on another tool's bookkeeping.
- Moving a temporary-gap source onto disk is a config change, not a code change.
- Anything shared with another user is keyed by book identity, never by path.

## Alternatives considered
- **Scan the cloud-synced copy:** forces downloads and slows scans.
- **Trust pipeline logs:** stale after moves, deletes, and reruns.
- **All Libib entries / files only:** duplicates disk books, or loses physical books.
