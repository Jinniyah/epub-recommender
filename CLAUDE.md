# CLAUDE.md — epub-recommender
# Updated 2026-12-11. Keep this file short: it loads every session.

## Startup
1. Open work is in GitHub issues (milestones = build order; `gh api repos/Jinniyah/epub-recommender/issues`). Read the current ticket's issue, then ONLY what it needs — use the doc map.
2. No speculative reads. No session handoff files. The issues are the source of truth for work.

## Doc map — read when…
| File | Read when |
|---|---|
| The ticket's GitHub issue | Always (start of session) |
| `docs/conventions.md` | Writing or reviewing code (rules by area, incl. testing) |
| `docs/design.md` | Scope, architecture, or data model is unclear |
| Issues labeled `requirements` | A ticket cites an FR/NFR/US ID |
| `docs/adr/README.md` | A design choice is involved; open a specific ADR only if needed |
| `docs/data-profile.md` | Touching ingest/catalog/Libib (real-data facts) |

## Environment
- Windows 11, PowerShell, backslash paths, `;` not `&&`.
- Repo: this folder · Library (never change it while working; the app only renames, with an OK per book, ADR-002) `F:\! OneDrive Backup\` minus `! eBooks, Software`.
- Running tests and migrations is OK as part of a plan or sprint; otherwise ask Jennifer to run them.

## Filesystem rules (critical)
- **Never `filesystem:edit_file`** (silently fails on CRLF). Read the FULL file → edit in memory → `write_file` the FULL file.
- Never write a partial file. No delete: `move_file` to `_session_XX_removed/`, Jennifer runs `git rm`.

## Invariants (details in conventions.md)
- Simple beats clever (design.md › v1 scope). No abstraction without a second real use.
- Never commit books, covers, blurbs, audio, personal data (reading history, Libib export, folder listings), secrets, or `config.local.toml`. Test data is synthetic.
- Work → Copy with version columns; stable Work IDs; names via alias lists (ADR-003/004).
- Reading history = dated events; status is derived (ADR-005). Only owned, present copies are recommended.
- LLM: schema-validated JSON, controlled vocab, no tools, output untrusted; why-this from scoring.
- Local server: 127.0.0.1, Host + Origin checks, launch-token header on POST, CSP, no debug (ADR-008).
- Shared code lives in `src/.../common/` and never imports app code (ADR-010).

## Definition of done (every ticket)
1. Code + tests that protect real rules (conventions.md → Testing); 80% coverage gate passes.
2. Relevant security rules covered by tests.
3. The ticket's issue is closed with a 2–4 line summary comment (the PR links it with `Closes #N`).
4. New lasting decision → new ADR + one line in `docs/adr/README.md`. Prefer amending an existing ADR in place over adding "amended by" chains.
5. New FR/NFR → update the matching `requirements` issue; changed scope → `docs/design.md`.

## Ticket labels
`requested` (Jennifer asked) · `suggested` (Claude suggested; first to cut) · `gated` · `area:*`. Ticket IDs in issue titles are area-prefixed and stable (e.g., ING-3).
