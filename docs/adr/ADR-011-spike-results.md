# ADR-011: Spike Results — Go, with Adjustments

**Status:** Accepted · **Date:** 2026-12-11, amended 2027-01-01 (graded recommendations, and how it turned out)

## Context
Four risky assumptions were tested on the real library before building, with throwaway scripts and a spending limit of $5:

| Question | Answer | What changed |
|---|---|---|
| Can messy file names be grouped into books? (SPK-1) | Yes, with exact keys. Fuzzy matching was mostly wrong | No fuzzy merging, and hand-labeling was cut |
| Can public sources fill in missing series numbers? (SPK-3) | About half of them | A thin lookup that only suggests |
| Can an AI describe books in a form the app can trust? (SPK-4) | Yes, if the format is enforced | Strict output, and an example book for every level |
| Are the recommendations any good? (SPK-5) | Good enough to go on | Scoring stays in charge, and AI ordering is optional |

## Decision
**Go**, with these adjustments:
- **Matching:** auto-merge only on the exact normalized key (author block + title). Fuzzy matches are review suggestions only; most were sibling books, box-set volumes, or near-identical titles. The review queue is small, so **SPK-2 is cut** and **CAT-5 is a CSV round-trip**.
- **Authorities:** build a **thin PKG-8**: Wikidata + ISFDB, cached, 1 request/second, results stored as reviewed suggestions with a `source`. Open Library isn't used for positions or for the titles of missing books: on 2026-12-31 it had a series position for 5,294 books in all, and knew none of 40 missing ones. **CAT-3 is cut**: grouping isn't the problem.
- **Descriptions:** books without one, in their files or in Libib, get it from **Open Library**. Its search service is only for small numbers (50 books in one go, one request a second), because its rules forbid bulk lookups. Many books at once would need its monthly data files. Only the title and the author's last name are sent. A description is used without a review, because the title and the author must both match exactly. It is cleaned to plain text, kept with its source in a table of its own, and used only while the book has no other.
- **Profiles:** require **strict Structured Outputs** plus schema validation, and **prompt v1**: an example book at every level of every scale (preferring books the reader has rated), a short justification before each score, and a simpler setting field. Estimated ~$2 for the full library.
- **Recommendations:** the app's own scoring makes the picks. The **AI rerank is optional and off by default**, because it graded no better and made each search slower (ADR-007).
- **After the trial,** more trial rounds were dropped for feedback in the app itself: the reader says why a pick doesn't fit, and that changes this search and later ones (ADR-007).

## The graded trial (SPK-5)
The reader wrote five requests in their own words and graded 60 picks: 0 (wrong), 1 (fine) or 2 (great). Half of them came from scoring alone, half had their order changed by the AI.

| | Scoring alone | With AI rerank |
|---|---|---|
| Average grade | **1.37** | 1.30 |
| Picks graded "great" | 15 of 30 | 13 of 30 |
| Best picks near the top (nDCG, 1 is perfect) | 0.82 | **0.89** |
| Extra time per search | none | 2 to 3 seconds |

What the wrong picks taught, all in the scoring now:
- The lowest number in the library isn't always the start of a series. A later book was offered as the first one (ADR-004).
- A wish that a book doesn't meet must cost it something, not only fail to help.
- The audience has to be a filter, or children's books turn up in adult requests.

**Limits:** five requests, one reader, and only part of the library described at the time. That's enough to choose a direction, not to claim a quality. The app will be measured again with real requests, after it has been in use for a while (REC-8).

## Key numbers
| Measure | Result |
|---|---|
| Filenames parsed (v1 sources) | 99.3% |
| Review queue (fuzzy pairs ≥ 80–85) | 8–25 |
| `#ZZ` positions filled by filenames + Libib | 24% |
| …plus Wikidata + ISFDB | ~55% |
| Valid profiles: JSON mode → strict Structured Outputs | 5% → 109/109 |
| LLM spend, first prompt → all trials | $0.12 → about $1.11 |

## Consequences
- Matching stays simple and predictable; misses surface in a short review CSV.
- About half of the unknown series positions still need manual entry or stay unknown. `#ZZ` is never treated as #01 (ADR-004).
- The first prompt's scales bunched in the middle: even a famously profane and violent book got no more than 2 out of 3. So no full run before the prompt was fixed.

## How it turned out
- **Profiles:** the whole library was described in one run, for the estimated $2.
- **Scales:** examples helped, but about one score in five still moves by a point between runs. So the reader can correct any score, and the correction wins (ADR-003).
- **Matching:** exact keys held up. Anything less certain is still the reader's decision.

## Alternatives considered
- **Looser fuzzy auto-merge:** merged different books in the same series.
- **Hand-label 200 pairs (SPK-2):** not worth it for a queue this small.
- **Plain JSON mode:** off-list values in 95% of profiles.
