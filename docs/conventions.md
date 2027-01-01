# epub-recommender — Conventions
# Read when writing or reviewing code. Each rule points to its ADR for the "why."

## Simplicity first (design.md › v1 scope)
- Prefer the simplest thing that meets the requirement. No abstraction until a second real use exists.
- Build the data model for a future feature only when it's cheap now and a migration later; otherwise wait.
- `common/` never imports app code (test-enforced). Tool-specific logic never goes in `common/` (ADR-010).

## Testing — tests must protect real rules (80% coverage gate)
- **Test behavior, not implementation:** call public functions with realistic synthetic input; assert outcomes.
- **Name each test after the rule it protects** (e.g., `test_zz_position_is_never_treated_as_first`).
- **Must-have tests:** every invariant below (identity, `#ZZ`, entry points, never recommend unowned/withdrawn/already-read, Read it flow, undo); every security rule; parsers on edge cases from `data-profile.md`; every bug fix gets a regression test first.
- **Don't write tests for:** framework code, trivial getters, template markup, or things only a library does.
- **No coverage padding.** Exclusions (launcher glue only) are listed in `pyproject.toml` with a reason. If a test wouldn't fail when its rule breaks, it doesn't count.
- **Fixtures per ticket** using the builders from FND-1; never real books or personal data.
- **Recommendation quality is measured by golden queries** (REC-8), not unit coverage.

## Data and identity
- Work → Copy, with version as Copy columns (`version_kind`, `derived_from_copy_id`) (ADR-003). Profiles and reading history attach to the Work.
- Stable Work IDs; the author+series+number+title key is a matching attribute (ADR-003).
- Names and series go through **alias lists** (pen names are aliases). Fuzzy title matching only within one author (ADR-004).
- Series: optional parent + entry-point overrides; `#ZZ` = unknown position, never #01 (ADR-004).
- Inferred fields carry a `source` value (filename, folder, file, Libib, authority, LLM, manual). Manual wins.
- Genre, subgenre, audience come only from the controlled vocabulary (ADR-006).
- Every Copy has a `collection` (where it came from); all collections are Jennifer's and all feed taste (ADR-003).
- Reading history = dated events, partial or unknown dates allowed; status derived (ADR-005).
- Files on disk are the source of truth; the epub-to-audio log is a hint (ADR-002).
- Deleted file → "missing"; Libib `deleted`/`removed` → "withdrawn". Never delete history.
- Normalize (NFC, apostrophes, dashes, retailer clutter) for matching only — a matching key never becomes a file name. Library files are only renamed by `renames.py`, after an OK per book; never overwritten, moved, deleted or edited (ADR-002).
- Recommendations require an owned, present copy (ADR-005).

## LLM (ADR-006, 007)
- Structured JSON validated against a schema; retry on malformed output.
- 0–3 scales anchored with famous books, not taken from the library (the prompt is public); prompts in version control.
- Profiles record model, prompt version, date, confidence.
- No tools or actions for the LLM; its output is untrusted input.
- "Why this" is built from actual scoring signals.
- Every LLM call goes to the cost log.

## Security (ADR-008) — each rule needs a test where it applies
- Server: 127.0.0.1; Host check; POST-only state changes with matching Origin + per-launch token header (incl. Read it, Undo, bulk, Exit); strict CSP (scripts, styles and fonts only from the app itself); no debug mode or switch.
- Untrusted HTML (EPUBs, Libib, LLM, shared files): sanitize with `nh3`; autoescape.
- Book files: zip-bomb caps, no extraction to disk, `defusedxml`, Pillow pixel limit — all formats.
- Show in folder: book IDs only, inside source folders; never opens the file.
- SQL parameterized; LLM-parsed filters allowlisted.
- CSV: UTF-8 BOM; escape leading `= + - @`.
- Logs: never the API key, prompts, or book text by default. API key lives in `keyring`.
- Pinned deps, pip-audit; no admin rights; no auto-update.

## Errors and logs
- A problem the reader can fix raises `AppError`: say what happened and what to do. It is shown as is, with no traceback.
- Anything else is a bug: let it reach the entry point, which logs the traceback and shows a short message.
- Log IDs, counts, and timings. Never put prompts, AI replies, or book text in a log or exception message.

## Database (ADR-009)
- Migrations are numbered `.sql` files; `PRAGMA user_version` tracks the current one. Never edit an applied migration — add a new one.
- Startup backup via the SQLite backup API; keep the newest one of each day, for the last N days.

## Windows
- Paths start with `!` → `.bat` launchers stay minimal (no delayed expansion); logic in Python.
- Long paths supported (215 chars measured); Unicode preserved everywhere.
- Scans skip files modified in the last few minutes, temp files, and non-book files.

## Pages and CSS
- One stylesheet for the whole app: `static/base.css`. Colors, fonts and spacing are named once, at its top. Pages use its shared classes and have no styles of their own.
- Home is on every page and in every panel. The back link returns to the page the reader came from.
- Messages and Undo use the one message bar. Undo restores everything the action changed.
- Esc closes what is open, and focus returns to the button that opened it. A dropdown changed with the arrow keys counts only after Enter or leaving it.
- Drawings and fonts are our own or freely licensed, with the license beside them.

## UI wording
- Sentence case, plain verbs.
- One name per action everywhere: Start reading → *In progress*; Read it → *Read*; Add to TBR → *TBR*; Not today; Life is too short (giving up on a book, or never wanting it; never "DNF"); Show in folder; Exit.
- Card hierarchy: primary Start reading, secondary Read it, then Add to TBR, everything else under More.
- Errors say what happened and what to do; empty states invite an action.
- Respect reduced motion; announce messages and card swaps to screen readers.
