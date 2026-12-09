# ADR-004: Reading History Is a List of Dated Events

**Status:** Accepted
**Date:** 2026-12-07

## Context
Reread mode is a core requirement, which means a book can be read more than once. A single status + finish date field can't record reading *Sabriel* in 2015 and again in 2023. Many past dates are only approximate ("around 2019").

## Decision
Store **reading events** — started, finished, didn't finish — each with a date of partial precision (year, year-month, or full date), an optional rating, and an optional reason (for didn't finish). Current status, "last read," reread counts, stats, and undo are all derived from the events.

## Consequences
- Rereads, "time since last read," and series momentum come for free.
- Undo is removing an event, not reconstructing a previous value.
- Queries for current status are slightly more complex; wrap them in one well-tested function.
- No fake January 1sts for year-only dates.

## Alternatives Considered
- **Status field + dates:** rejected — can't represent rereads; loses history on every change.
