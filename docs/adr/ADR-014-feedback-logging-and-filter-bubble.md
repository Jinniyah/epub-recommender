# ADR-014: Impression Logging from Day One; Soft, Fading Feedback

**Status:** Accepted
**Date:** 2026-12-07

## Context
Improving recommendations later requires knowing what was shown, where, and for which request — data that cannot be reconstructed after the fact. Meanwhile, every negative signal narrows future recommendations; over time, hard penalties can trap a reader in one corner of her library (a filter bubble). LLMs also know famous books better, which buries obscure titles (popularity bias).

## Decision
- Log every **impression** (work shown, position, request, mode, scoring version) from the first release.
- Each feedback signal has a defined meaning and strength: shown-not-picked (very weak), reroll (weak, short-lived), Not today (situational, expires), Never + reason (strong), Start reading (medium), finished + loved (strong), didn't finish (depends on the reason; "wrong mood" doesn't count against the book).
- Penalties are **soft and fade over time**; no trait-level penalty from a single data point.
- A labeled **"Something different"** wildcard appears in result lists and occasionally in daily picks.
- Track **coverage** (share of the library ever recommended) and apply a **hidden-gem** boost to never-shown unread books.

## Consequences
- Measurable quality: pick rate, finish rate and rating vs. self-chosen books, coverage, variety — compared across scoring versions (in place of A/B testing).
- Slightly more storage and logic; impression data is personal and stays local.

## Alternatives Considered
- **Add logging later:** rejected — the history can't be backfilled.
- **Hard filters for turn-offs:** rejected — causes the filter bubble.
