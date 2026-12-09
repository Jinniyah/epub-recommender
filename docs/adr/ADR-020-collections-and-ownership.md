# ADR-020: Collections

**Status:** Accepted — second collection deferred to ING-8 (ADR-023); Q7 answered
**Date:** 2026-12-07 (amended 2026-12-08: Q7 — all collections are Jennifer's)

## Context
Every library folder holds Jennifer's books. The folders are split by **store account** (Kindle, a second Kindle account, Kobo, Nook, Chirp) so she knows which account to open or re-download a book from. One folder of 2,000+ books (a second Kindle account) overlaps the main library only slightly. Including it in v1 roughly doubles matching, review, and profiling work.

## Decision
- Every Copy has a **collection** column from v1, set per source in the config. It names the **store account** the copy comes from (Kindle, Kindle 2, Kobo, Nook, Chirp; Cleaned and AI audio for locally made copies). It is a label, not an owner.
- The second source is configured but disabled until ING-8. Then (Q7):
  - Its books are **included in results by default**, like any other owned book. No collection filter or chip.
  - The **book detail shows each copy's collection**, so Jennifer knows which account to use. That's the only place it appears.
  - They **feed the taste model** like every other book — all collections are Jennifer's.
- A Work in several collections is still one Work, with one card. Overlap is small, so this is a minor case, not a design driver.

## Consequences
- Enabling the second collection needs no migration — a config change plus the collection line on the detail page.
- No per-collection taste rules or filters to build or test.

## Alternatives Considered
- **Second collection in v1:** deferred — roughly doubles matching and profiling work.
- **Exclude it from taste / hide it behind a filter:** rejected (Q7) — they're Jennifer's books.
- **No collection field until later:** rejected — would force a migration.
