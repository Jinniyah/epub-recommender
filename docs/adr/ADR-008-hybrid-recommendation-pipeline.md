# ADR-008: Hybrid Recommendation Pipeline

**Status:** Accepted — v1 scope per ADR-023
**Date:** 2026-12-07

## Context
This is a single-user, content-based, query-driven recommender over a small catalog (an estimated 3,500–4,500 works). Collaborative filtering doesn't apply. Two jobs differ: answering a request, and recommending unasked (daily picks). Explanations must be honest.

## Decision
1. **Hard filters:** owned copy present, format, read status, mode, "don't recommend."
2. **Scoring** over the full catalog: **query match** plus **personal fit**. In v1, personal fit comes from the config's preferences and loved books; later, from a taste model built on reading events (REC-12). Genre is a soft boost (ADR-009).
3. **LLM rerank** of the top 20–40 candidates.
4. **Post-processing:** series entry point / next unread, one card per work, simple variety (one per series, 1–2 per author).

Later additions (after v1, using EventLog data): fading penalties, hidden-gem boost, wildcard, subgenre spread, reread mode.

The "why this" line is built from the actual scoring signals. The query parser's output is validated against an allowlist. Target latency: under 5 seconds.

## Consequences
- Deterministic, testable core with the LLM adding judgment at the edges.
- Every stage can be evaluated with the golden queries.
- Scoring weights need tuning; the scoring version is recorded in the EventLog (ADR-014).

## Alternatives Considered
- **Pure LLM (whole catalog in the prompt):** rejected for production — cost, latency, inconsistency.
- **Pure scoring, no rerank:** possible offline fallback, weaker on nuanced requests.
