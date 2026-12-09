# ADR-022: Books Read Elsewhere Inform Taste but Are Never Recommended

**Status:** Accepted — built in TRK-9 (after v1, ADR-023)
**Date:** 2026-12-08

## Context
Jennifer also borrows books from a library app. Those reads are real taste signals — often in genres her owned library barely covers — and can start series she owns later books of. The app's promise is recommending books she owns. No public library-app API is assumed.

## Decision
- A Work with **zero copies** is valid from v1; no special schema needed.
- TRK-9 adds: "Add a book I read elsewhere" (search) → Reading or Finished + rating; an optional **Loan** record (source, dates); a **Want to own** flag with list + CSV export. Loan and WantToOwn tables arrive with TRK-9.
- These reads count toward the taste model, stats, and series progress.
- The "owned copy present" filter means these Works are **never recommended**.

## Consequences
- Taste reflects all reading, not just owned shelves.
- Manual entry until a library app offers an export.

## Alternatives Considered
- **Ignore borrowed books:** rejected — loses taste signal and breaks series continuity.
- **Recommend unowned books:** rejected — out of scope.
