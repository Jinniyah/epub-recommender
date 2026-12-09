# epub-recommender — Completed Items (Portfolio Changelog)
# Last updated: 2026-12-08 · Sessions completed: A, B, C
# Archive — not startup reading. Active backlog -> docs/backlog.md

---

## Sprint log
| Sprint | Dates | Outcome |
|---|---|---|
| 0 — Decisions | 2026-12-07 → | 0.1 Libib export review ✅, 0.2 F: inventory ✅ (facts in `data-profile.md`); independent design review applied (ADR-023); DEC-1 ✅, DEC-3 ✅, DEC-4 ✅ (Session C) |

---

## Session C — Open questions answered (2026-12-08)

Jennifer answered the 14 questions that could be answered now, one at a time. The three
"check in code" questions (DEC-1) were answered by reading epub-to-audio, epub-renamer,
and epub-automation, then confirmed with her.

- **[x] DEC-4 — Library (Q23–Q26):** TBR tracked in the app only, not in Libib. `#ZZ`
  confirmed as "in a series, position unknown." Cleaned folder: skip `_cln_ERROR` files,
  ignore `Originals` (pre-clean backups). Later the same day: only one cleaned version is
  tracked, so the extra-cleaned subfolder is skipped and `cleaning_level` was dropped. `! To Convert to Audio` is skipped. → `data-profile.md`, config.
- **[x] DEC-3 — Web framework (Q18):** Flask, served by waitress (ADR-024).
- **[x] DEC-1 — Sister tools (Q19, Q20, Q22):** audio tags carry no source version, so
  the app doesn't track it. The tools take one EPUB or a folder, not a CSV, so the
  naming-check CSV is a reference list only, and **INT-2 was cut**. LLM client ported from
  epub-automation with OpenAI or Gemini set in config (ADR-025).
- **Product (Q10–Q16):** PC only; series start at the lowest position (#0.5 first,
  ADR-017 amended); cleaned copies via a global setting plus a per-search override; daily
  picks get a "sometimes a loved reread" setting; anthologies and collections only when
  asked (new work-type field); no multi-user; second user also on Windows (Windows-only non-goal).

Result: 101 open (v1 51 + 3 gated). Remaining questions are all deferred with their
features (Q17, Q21). Q7 answered at the end of the session: every folder is Jennifer's; the
collection is just a source/account label shown on the book detail, and all of it feeds taste (ADR-020).

---

## Session B — Independent design review applied (2026-12-08)

An independent review (fresh Opus 5.5 session, given only the docs and a "find problems
and simplify; no new features" brief) judged the design sound but v1 too large. Applied
with Jennifer's decisions (ADR-023):

- Shared code stays in-repo under `common/` (boundary test-enforced); extracted at INT-3.
- v1 = Jennifer's collection + Libib physical copies; second collection, Libib-only Audible, and
  Open in Audible/Chirp deferred. Guiding rule: **schema ready now, features later**
  (collection column from day one; Works may have zero copies).
- Version became columns on Copy; Impression + Feedback merged into EventLog; Job,
  Aggregate, Override, Loan, WantToOwn deferred to their features.
- Authority control lightened to alias lists + series parents and entry-point overrides;
  external sources gated on SPK-3; multiple reading orders → SER-6.
- v1 recommender uses a config preferences block; taste model, reread mode, and scoring
  extras moved after v1 (REC-12–14).
- Foundation lightened: numbered SQL migrations, startup backups, per-ticket fixtures,
  Origin + launch-token header in place of CSRF tokens. **80% coverage kept**, with new
  "tests must protect real rules" conventions.
- Document contradictions fixed (stage count, ticket references, ADR statuses, work-count
  estimate, undefined `priority`).
- Also added earlier this session: books read elsewhere (TRK-9, ADR-022).

Result: v1 = 54 tickets + 3 gated (was 64), each smaller in scope; 105 open overall.

---

## Session A (continued) — Cleanup and build-order reorganization (2026-12-07)

Goal: make the plan easy to follow and cheap to load as the project grows.

- **Backlog rebuilt in build order** with stable area-prefixed IDs (DEC, SPK, FND, PKG,
  DATA, ING, CAT, PRF, REC, UI, TRK, SER, EXP, SET, QA, INT, REL), sprints as section
  headers, and tickets that reference FR/NFR IDs instead of restating them.
  `sprints.md` was merged into the backlog (moved to `_session_A_removed/`).
- **Duplicates merged** (125 → 103 open).
- **Order fixes:** secure web-server skeleton and Exit moved into Foundation; evaluation
  harness into the Recommend sprint; backup/restore into v1.
- **Context diet:** short CLAUDE.md with doc map and definition of done; `conventions.md`;
  ADR one-line index; `data-profile.md`.

### Old → new ticket IDs
| Old | New | Old | New | Old | New |
|---|---|---|---|---|---|
| 0.3 | DEC-1 | 5.1 | ING-1 | 8.2 | UI-2 |
| 0.4 | DEC-2 | 5.2 | ING-2 | 8.3 | UI-3 |
| 0.5 | DEC-3 | 5.3 | ING-3 | 8.4 | UI-4 |
| 0.6 | UI-1 | 5.4, 16.7, 5.9, 5.13 | CAT-4 (5.13 hints in ING-5) | 8.5, 8.10 | UI-7 |
| 0.7 | QA-3 | 5.5 | ING-4 | 8.6, 8.11 | UI-5 |
| 1.6 | SPK-1 | 5.6 | ING-5 | 8.8 | UI-8 |
| 1.8 | SPK-2 | 5.7 | ING-6 (→ ING-5 in Session B) | 8.9, 9.6 | UI-6 |
| 1.7 | SPK-3 | 5.8 | CAT-5 | 9.8 | TRK-1 |
| 1.1, 1.2 | SPK-4 | 5.10 | ING-7 | 9.9, 9.4 | TRK-2 |
| 1.3, 1.4 | SPK-5 | 5.11, 16.3 | CAT-2 | 14.4 | TRK-3 |
| 1.5 | SPK-6 | 5.12, 16.2 | CAT-1 | 9.1 | TRK-4 |
| 2.1–2.6 | FND-1–6 | 16.4 | CAT-3 | 9.2 | TRK-5 |
| 2.7, 2.8 | FND-7 (→ FND-1 in Session B) | 6.1, 6.7, 16.5 | PRF-1 | 9.3 | TRK-6 |
| 8.1, 8.7 | FND-8 | 6.2–6.4 | PRF-2–4 | 9.5 | TRK-7 |
| 3.1, 3.2 | PKG-1 (removed in Session B), 2 | 6.5, 6.6 | PRF-5, 6 | 9.7 | TRK-8 |
| 16.1 | PKG-3 | 7.1–7.7 | REC-1–7 | 10.1–10.5 | SER-1–5 |
| 3.3, 16.8 | PKG-4 | 7.11, 14.1 | REC-8 | 11.1–11.8 | EXP-1–8 |
| 3.4, 3.5 | PKG-5 | 7.8–7.10 | REC-9–11 | 12.1, 12.2 | SET-1 |
| 3.6, 3.7 | PKG-6, 7 | 4.1, 4.5 | DATA-1 | 12.3–12.5 | SET-2–4 |
| 16.9 | PKG-8 | 4.2–4.4 | DATA-2–4 | 13.1, 13.2 | INT-1, 2 (INT-2 cut in Session C) |
| 3.8 | INT-3 | 16.6 | FND-2 + REC-2/3 | 14.2 | QA-1 |
| 14.3, 14.5 | QA-2 + DoD | 15.1–15.4 | REL-1–4 | (new) | DEC-4, ING-8 |

---

## Session A (continued) — Librarian review, "Read it," and review round 2 (2026-12-07)

A librarian/cataloger review reframed ad hoc problems as standard library problems
(work/version/copy, authority control, series hierarchy, controlled vocabulary,
collections — ADR-016–020). Jennifer added the **Read it** button (ADR-021). Re-runs of
the engineering, recommender, UX, and security reviews added a catalog stage,
data-quality spikes, and per-work profiles.

## Session A (continued) — 0.1 Libib export review + 0.2 F: inventory (2026-12-07)

Replaced assumptions with facts; details in `data-profile.md`. Personal data was
analyzed in a scratch area only.

## Session A — Brainstorm and project setup (2026-12-07)

An idea ("recommend my next read from books I already own, from a plain-English mood")
became a reviewed set of requirements and a scaffolded project. Full record:
`brainstorm/2026-12-07-brainstorm-and-reviews.md`.
