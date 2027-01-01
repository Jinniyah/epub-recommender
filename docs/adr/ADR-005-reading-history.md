# ADR-005: Reading History Is Dated Events, Owned by the App

**Status:** Accepted · **Date:** 2026-12-08

## Context
Rereads mean a book can be read more than once, and many past dates are approximate ("around 2019"). Libib holds status and ratings but is barely maintained (34 statuses for 3,463 items) and has no write API. With so little history, the recommender has no taste data on day one (cold start).

## Decision
- Store **reading events** — started, finished, didn't finish — each with a partial-precision date (year, year-month, or full), optional rating, and optional reason. Status, last read, reread counts, and undo are **derived** from events. A reader who picks another status adds or removes events. Each such change keeps the book's whole history from before and after it in the EventLog, so Undo restores exactly that, and is refused once the book has changed again.
- The **TBR list** holds owned books that were never read, in the reader's order, by Work ID. It is a reading status in the app, but not an event. A book leaves it by itself once it is started, read or given up on, and Undo restores its place.
- **Libib seeds** the events on first import; after that **the app is the source of truth**. An optional CSV export can update Libib later.
- A **book read elsewhere**, such as from a library, is a work without copies (ADR-003) that the reader adds. It counts for its series, is never recommended or counted as owned, and is found again by author and title if it's bought later. Only where it came from and the finish date are kept, no loan dates. Its rating can teach the app once the AI described it, so its title, author and series are sent, unless the reader unticks that. Ratings, dates and reading status are never sent.
- **Cold start:** v1 taste comes from a `[preferences]` block in the config (likes, turn-offs, loved books). Bulk marking (series, sub-series, author) and a **Read it** button on every card fill history through normal use: Read it records a finished event, dated today unless the reader changes or clears the date, swaps in the next-best pick, and offers Undo and an optional rating. Marking many books at once starts without a date, because a whole series was hardly finished today. It never adds ratings, and has one Undo for all of them.
- Every impression and feedback action goes to an **EventLog** from the first release, so a taste model can be built later from real data.

## Consequences
- Rereads and "time since last read" come free; undo removes an event; no fake January 1sts.
- The database now holds irreplaceable data, so backup and tested restore are in v1 (ADR-009).
- Status queries are slightly more complex; they live in one well-tested function.

## Alternatives considered
- **Status field + dates:** can't represent rereads; loses history on each change.
- **Libib as master:** isn't kept current, so recommendations would be wrong.
- **Setup screen in v1:** the config block gives the same signal with less code.
