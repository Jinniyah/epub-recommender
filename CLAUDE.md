# CLAUDE.md — epub-recommender
# Updated 2026-12-08. Keep this file short: it loads every session.

## Startup
1. Read `docs/backlog.md` (open work, build order). Then read ONLY what the current ticket needs — use the doc map.
2. No speculative reads. No session handoff files. The backlog is the source of truth.

## Doc map — read when…
| File | Read when |
|---|---|
| `docs/backlog.md` | Always (start of session) |
| `docs/conventions.md` | Writing or reviewing code (rules by area, incl. testing) |
| `docs/requirements-design.md` | A ticket cites an FR/NFR ID, or scope is unclear |
| `docs/adr/README.md` | A design choice is involved; open a specific ADR only if needed |
| `docs/data-profile.md` | Touching ingest/catalog/Libib (real-data facts) |
| `docs/open-questions.md` | A ticket depends on an unanswered Q |
| `docs/backlog_completed.md`, `docs/brainstorm/` | History only — rarely |

## Environment
- Windows 11, PowerShell, backslash paths, `;` not `&&`.
- Repo: this folder · Library (read-only) `F:\! OneDrive Backup\` minus `! eBooks, Software`.
- Running tests and migrations is OK as part of a plan or sprint; otherwise ask Jennifer to run them.

## Filesystem rules (critical)
- **Never `filesystem:edit_file`** (silently fails on CRLF). Read the FULL file → edit in memory → `write_file` the FULL file.
- Never write a partial file. No delete: `move_file` to `_session_XX_removed/`, Jennifer runs `git rm`.

## Invariants (details in conventions.md)
- Simple beats clever (ADR-023). No abstraction without a second real use.
- Never commit books, covers, blurbs, audio, personal data (reading history, Libib export, folder listings), secrets, or `config.local.toml`. Test data is synthetic.
- Work → Copy with version columns; stable Work IDs; names via alias lists (ADR-003/016/018).
- Reading history = dated events; status is derived (ADR-004). Only owned, present copies are recommended.
- LLM: schema-validated JSON, controlled vocab, no tools, output untrusted; why-this from scoring.
- Local server: 127.0.0.1, Host + Origin checks, launch-token header on POST, CSP, no debug (ADR-010).
- Shared code lives in `src/.../common/` and never imports app code (ADR-006).

## Definition of done (every ticket)
1. Code + tests that protect real rules (conventions.md → Testing); 80% coverage gate passes.
2. Relevant security rules covered by tests.
3. `docs/backlog.md` updated: ticket checked, then moved to `backlog_completed.md` with a 2–4 line summary.
4. New lasting decision → new ADR + one line in `docs/adr/README.md`.
5. New FR/NFR or changed scope → `requirements-design.md` updated.

## Ticket tags
[J] Jennifer asked · [C] Claude suggested (first to cut) · ⛔ gated. IDs are area-prefixed and stable (e.g., ING-3).
