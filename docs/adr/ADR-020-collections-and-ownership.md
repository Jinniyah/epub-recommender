# ADR-020: Collections and Ownership

**Status:** Accepted — family collection deferred to ING-8 (ADR-023); details pending Q7
**Date:** 2026-12-07 (amended 2026-12-08)

## Context
A second folder holds 2,000+ books in a family member's collection that may not reflect Jennifer's taste. Including it in v1 roughly doubles matching, review, and profiling work.

## Decision
- Every Copy has a **collection** column from v1, set per source in the config (all v1 sources = "Jennifer").
- The family source is configured but disabled until ING-8. Then: searches can include/exclude collections, only the owner's collection feeds the taste model, and stats are per collection.
- A Work owned in several collections is still one Work.

## Consequences
- Adding the family collection later needs no migration — a config change plus one filter and one taste rule.

## Alternatives Considered
- **Family collection in v1:** deferred — cost and an open question (Q7).
- **No collection field until later:** rejected — would force a migration.
