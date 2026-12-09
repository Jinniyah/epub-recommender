# ADR-021: Cold Start — Config Preferences, Bulk Marking, and "Read it"

**Status:** Accepted — v1 taste source per ADR-023
**Date:** 2026-12-07 (amended 2026-12-08)

## Context
Libib holds only 34 statuses and 19 ratings for 3,463 items. Most finished books would look unread, and there's no history to learn taste from.

## Decision
- **v1 taste:** a `[preferences]` block in the config (likes, turn-offs, loved books) feeds scoring and the rerank prompt. A setup screen (TRK-1) replaces it after v1.
- **Bulk read marking** (TRK-2): whole series, sub-series, or author, with undo.
- **"Read it" button** on every card:
  1. Records a *finished* event, date unknown (source = Read it).
  2. Swaps in the next-best pick; Undo offered.
  3. Optional rating: Loved / Fine / Not for me. Loved + series → next unread book in that series.
  4. Offers "Read the whole series?"
- Read it alone = mildly positive; with a rating, strength follows the rating. Never a rejection.
- Read it events and impressions go to the EventLog so the later taste model (REC-12) and the already-read-rate metric have data.

## Consequences
- History fills in through normal use.
- v1 personalization works on day one with no extra screens.

## Alternatives Considered
- **Setup screen in v1:** deferred — the config block gives the same signal with less code.
- **Infer "read" from ownership:** rejected — owning ≠ reading.
