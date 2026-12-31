# ADR-011: Spike Results — Go, with Adjustments

**Status:** Accepted · **Date:** 2026-12-11

## Context
Four risky assumptions were tested on the real library before building: data quality and match rate (SPK-1), authority coverage (SPK-3), the profile prompt (SPK-4), and recommendation quality (SPK-5, pending golden queries). Gated tickets waited on the results.

## Decision
**Go**, with these adjustments:
- **Matching:** auto-merge only on the exact normalized key (author block + title). Fuzzy matches are review suggestions only; most were sibling books, box-set volumes, or near-identical titles. The review queue is small, so **SPK-2 is cut** and **CAT-5 is a CSV round-trip**.
- **Authorities:** build a **thin PKG-8**: Wikidata + ISFDB, cached, 1 request/second, results stored as reviewed suggestions with a `source`. Open Library isn't used for positions or for the titles of missing books: on 2026-12-31 it had a series position for 5,294 books in all, and knew none of 40 missing ones. **CAT-3 is cut**: grouping isn't the problem.
- **Descriptions:** books without one, in their files or in Libib, get it from **Open Library**. Its search service is only for small numbers (50 books in one go, one request a second), because its rules forbid bulk lookups. Many books at once would need its monthly data files. Only the title and the author's last name are sent. A description is used without a review, because the title and the author must both match exactly. It is cleaned to plain text, kept with its source in a table of its own, and used only while the book has no other.
- **Profiles:** require **strict Structured Outputs** plus schema validation, and **prompt v1**: an example book at every level of every scale (preferring books the reader has rated), a short justification before each score, and a simpler setting field. Estimated ~$2 for the full library.
- **SPK-5** golden queries are still pending and may adjust scoring (ADR-007).

## Key numbers
| Measure | Result |
|---|---|
| Filenames parsed (v1 sources) | 99.3% |
| Distinct works | ~3,240 |
| Review queue (fuzzy pairs ≥ 80–85) | 8–25 |
| `#ZZ` positions filled by filenames + Libib | 24% |
| …plus Wikidata + ISFDB | ~55% |
| Valid profiles: JSON mode → strict Structured Outputs | 5% → 109/109 |
| Spike LLM spend | $0.12 |

## Consequences
- Matching stays simple and predictable; misses surface in a short review CSV.
- About half of the unknown series positions still need manual entry or stay unknown. `#ZZ` is never treated as #01 (ADR-004).
- v0 scales bunched in the middle (no profanity or violence above 2 for a famously profane, violent book); prompt v1 must fix this before profiling the whole library.

## Alternatives considered
- **Looser fuzzy auto-merge:** merged different books in the same series.
- **Hand-label 200 pairs (SPK-2):** not worth it for a queue this small.
- **Plain JSON mode:** off-list values in 95% of profiles.
