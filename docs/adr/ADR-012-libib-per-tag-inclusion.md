# ADR-012: Libib Entries Are Included Per Tag

**Status:** Accepted
**Date:** 2026-12-07

## Context
Libib lists books with no file on F:. Some are permanent (physical books, Audible, Chirp); some are a temporary gap (Google Play books being moved to F:); some are already covered by F: folders (Kindle, Kobo, Nook). A hardcoded rule kept being revised during the brainstorm.

## Decision
Each Libib tag gets an **include/exclude toggle** on the sources screen. Defaults: physical, Audible, Chirp included; Google Play excluded for now; Kindle/Kobo/Nook excluded (covered by F:). Libib-only entries become Copies of a Work, matched to files where they exist. The gap between Libib and F: stays the reconcile tool's job, with a one-line summary and link on the sources screen.

## Consequences
- Finishing the Google Play migration is a toggle flip, not a code change.
- A second user can configure their own tags.
- Physical and purchased-audio cards have no EPUB: covers/blurbs come from ISBN lookups, and recaps fall back to labeled LLM knowledge.

## Alternatives Considered
- **Files only:** rejected once physical books and Audible/Chirp were included.
- **All Libib entries:** rejected — would duplicate F: books and surface temporary gaps.
