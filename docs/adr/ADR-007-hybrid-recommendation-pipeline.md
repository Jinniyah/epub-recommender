# ADR-007: Hybrid Recommendation Pipeline

**Status:** Accepted · **Date:** 2026-12-08

## Context
This is a single-user, content-based, query-driven recommender over about 4,000 works, so collaborative filtering doesn't apply. Explanations must be honest. Many books blend genres, so a hard genre filter would hide good picks. Over time, hard negative signals trap a reader in one corner of the library (a filter bubble), and LLMs favor famous books (popularity bias).

## Decision
1. **Hard filters:** an owned copy is present, format, read status, mode (new / continue), "don't recommend," and collections or anthologies only when asked.
2. **Score** the whole catalog: **query match + personal fit**. In v1, personal fit comes from the config preferences; later, from a taste model built on the EventLog. **Genre is a soft boost**: near-misses rank lower and are labeled ("sci-fi, reads like fantasy").
3. **LLM rerank** of the top 20–40.
4. **Post-processing:** series entry point or next unread (ADR-004), one card per Work, simple variety (one per series, one or two per author).

The "why this" line is built from the actual scoring signals. The query parser's output is checked against an allowlist. Target: under 5 seconds.

**Feedback is soft:** each signal has a defined strength, penalties fade over time, and no trait is penalized from one data point. Later, a labeled wildcard and a hidden-gem boost counter the bubble and popularity bias.

## Consequences
- A deterministic, testable core, with the LLM adding judgment at the edge.
- Quality is measured with graded **golden queries** and EventLog metrics (pick rate, finish rate, coverage), compared across scoring versions in place of A/B tests.
- Weights need tuning; the scoring version is logged with every impression.

## Alternatives considered
- **Pure LLM over the whole catalog:** cost, latency, inconsistency.
- **Pure scoring, no rerank:** weaker on nuanced requests; kept as an offline fallback.
- **Strict genre filter / hard turn-off filters:** hides cross-genre books; causes the filter bubble.
