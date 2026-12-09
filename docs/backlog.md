# epub-recommender — Backlog (build order)
# v0.8 · 2026-12-08 · Open questions answered (Q10–16, Q18–20, Q22–26): DEC-1, DEC-3, DEC-4 done; Flask (ADR-024); LLM client from epub-automation (ADR-025); INT-2 cut (Q20). Cleaned folder renamed to the convention + order prefixes (data-profile).
# Previous: v0.7 build-order fixes · v0.6 design review (ADR-023) · v0.5 books read elsewhere · v0.4 build order + stable IDs (map in backlog_completed.md).

Single source of truth for open work. Sprints are in build order; each builds only on the ones above it, and tickets within a sprint are listed in the order to build them.
Ticket = one session, one deliverable. Details live in `requirements-design.md` (FR/NFR) and ADRs — tickets don't restate them.
`[ ]` open · `[~]` in progress · `[x]` done (then moved to backlog_completed.md) · `⛔` gated (built only if its condition is met)
**[J]** Jennifer asked · **[C]** Claude suggested (first to cut). Definition of done: CLAUDE.md.

---

# Milestone v1 — open → ask → good pick → Start reading / Read it → next pick
*Scope (ADR-023): Jennifer's collection (JM Repo, Kobo, Nook, Cleaned, AI audio, Chirp folder) + Libib physical copies. Taste comes from a preferences block in the config.*

## Sprint 0 — Decisions *(in progress; 0.1, 0.2, DEC-1, DEC-3, DEC-4 done)*
- [ ] **DEC-2** [C] Prioritize post-v1 work (Must/Should/Could/Won't); write the non-goals list.
- [ ] **UI-1** [C] Mockups: results, card + Read it swap, series shelf — settles card fields before scoring is built.

## Sprint 1 — Spikes *(throwaway code; SPK-6 decides cuts)*
- [ ] **SPK-1** [C] Data quality: group F:/Libib copies into works; distinct works, auto-match rate, review-queue size, `#ZZ` fillable from Libib + filenames.
- [ ] **SPK-2** ⛔ [C] Hand-label ~200 match pairs — only if SPK-1's match rate is low or the queue is large.
- [ ] **SPK-3** [C] Authority coverage on ~100 works (ISFDB / Open Library / Wikidata) — decides whether CAT-3/PKG-8 are built.
- [ ] **SPK-4** [C] Profile prompt v0 (appeal factors, work type, draft genre list, anchored 0–3) on ~100 known books; cost/time.
- [ ] **SPK-5** [C] 10–15 graded golden queries; naive scorer + LLM rerank; leave-one-out.
- [ ] **SPK-6** [C] Write-up + ADR: go/adjust/stop; decide SPK-2, CAT-3/PKG-8, and CAT-5 (screen vs. CSV round-trip).

## Sprint 2 — Foundation
- [ ] **FND-1** [J] Scaffold: `pyproject.toml`, `src/` with `common/` boundary (never imports app code — enforced by a test), CLI entry, minimal `run.bat`, tiny fixture builders (EPUB, audio folder, Libib CSV).
- [ ] **FND-2** [J] Config loader + example (sources: type, role, layout, collection, skip_dirs, skip_name_patterns; Libib tag rules; preferences block; LLM provider/model) + API key via `keyring`.
- [ ] **FND-4** [C] SQLite (WAL); numbered `.sql` migrations with `PRAGMA user_version`; startup backup via the SQLite backup API, keep last N.
- [ ] **FND-5** [C] Logging (redaction; no prompts/book text) + error conventions.
- [ ] **FND-6** [C] CI: ruff, pytest with 80% coverage gate, pip-audit. Turn on Dependabot + secret scanning in repo settings.
- [ ] **FND-8** [J/C] Secure web skeleton on Flask + waitress (ADR-024, ADR-010): 127.0.0.1, Host check, Origin check on POST, launch token header, autoescape + `nh3`, CSP, no debug; Exit + "off" page.

## Sprint 3 — Common code *(in-repo `src/.../common/`; extracted to a package at INT-3)*
- [ ] **PKG-2** [J] Naming parser from epub-renamer (#07.5, `#ZZ`, `#00`, ranges `#01-03`) + optional reading-order prefix (e.g., `AB01 - `, `CD 00 - `, `Short Name 01 - `, `Name 01-03 - `, `X28 - ` — ends in a number/range, parsed before the author; data-profile).
- [ ] **PKG-3** [C] Normalization rules (FR135).
- [ ] **PKG-4** [C] Safe book-file reader: EPUB metadata + cover; non-EPUB metadata-only or skip (FR137, NFR5).
- [ ] **PKG-5** [C] CSV helpers (BOM, formula escaping) + path-safety helper (roots passed in).
- [ ] **PKG-6** [J] Matcher: author-blocked fuzzy, confidence (threshold from SPK-1/2); alias lookup passed in by the caller.
- [ ] **PKG-7** [J] LLM client ported from `epub-automation\pipeline\ai_providers` (OpenAI + Gemini + Null, ADR-025): schema-validated JSON, retry; returns token usage to the caller (the app writes CostLog).

## Sprint 4 — Data model *(ADR-016 as amended by 023)*
- [ ] **DATA-1** [C] Work (may have zero copies; work type: novel / collection / anthology); Copy (Work link empty until cataloged) with format, version columns (`version_kind`, `derived_from_copy_id`), collection, narrator, condition, status (present/missing/withdrawn), source columns for inferred fields.
- [ ] **DATA-2** [C] Person + aliases (pen names are aliases; seeded/edited via CSV); Series + aliases, optional parent, one position, entry-point override.
- [ ] **DATA-3** [C] ReadingEvent (partial/unknown dates, reason, rating, source) + derived status.
- [ ] **DATA-4** [C] Profile, EventLog (impressions + feedback, incl. replacement chains), CostLog, MatchDecision; raw Libib rows kept for catalog hints.

## Sprint 5 — Ingest *(creates copies; does not create Works)*
- [ ] **ING-1** [J] Scanner: enabled sources, both layouts, incremental, skip rules (incl. per-source skip_dirs / skip_name_patterns), missing status, problems report (skipped `_cln_ERROR` files listed as "corrupted — replace").
- [ ] **ING-2** [J] Naming check + CSV list in renamer plan format (FR4; reference only).
- [ ] **ING-3** [J] Sanitized blurbs + cached cover thumbnails; placeholder cover when none.
- [ ] **ING-4** [J] Audiobook folders (AI + Chirp): chapters, duration, narrator, cover.
- [ ] **ING-5** [J] Libib import: raw rows stored (series hints, "Found in:", status/rating); withdrawn flagged; physical copies created (format + condition).

## Sprint 6 — Catalog *(creates Works; order matters)*
- [ ] **PKG-8** ⛔ [C] Authority adapters (cache, rate limits) — only if SPK-3 says needed.
- [ ] **CAT-3** ⛔ [C] External ID lookups to aid grouping — only if SPK-3 says needed.
- [ ] **CAT-1** [C] Author alias list: seed from the data, handle AI/Chirp quirks; editable CSV.
- [ ] **CAT-4** [J/C] Group copies into Works; set version columns (cleaned comes from the source role — everything in Cleaned is cleaned; dramatized; audio output); omnibus files (`#01-03` ranges, incl. loose Cleaned omnibuses) linked as omnibus copies; link Libib rows to Works and seed ReadingEvents from Libib statuses.
- [ ] **CAT-5** [C] Match review per SPK-6: CSV round-trip or simple screen; decisions survive re-scans.
- [ ] **CAT-2** [C] Series aliases, parents, positions, entry-point overrides (Valdemar, Discworld, Mistborn…); filename order prefixes seed the reading order, `#NN` stays the published/sub-series number; universe standalones placed by prefix; fill `#ZZ` from Libib + filenames.

## Sprint 7 — Profiles
- [ ] **PRF-1** [J/C] Controlled vocabulary + profile schema v1 (appeal factors + project fields incl. work type, don't-recommend flag) + anchors (ADR-019).
- [ ] **PRF-2** [J] Enrichment job: per work, cost preview, budget cap; resumable = "profile works without a current profile."

## Sprint 8 — Recommend
- [ ] **REC-1** [J] Query parser → controlled filters (incl. "short stories / anthologies", cleaned); allowlisted; cached.
- [ ] **REC-2** [J] Hard filters: owned copy present, format, status, mode, don't recommend, collections/anthologies only when asked (Q14).
- [ ] **REC-3** [J] Standing preferences + loved books from the config, fed into scoring and the rerank prompt.
- [ ] **REC-4** [J/C] v1 scoring: query match + preferences, genre soft boost with near-miss labels.
- [ ] **REC-5** [C] LLM rerank top 20–40; why-this from scoring.
- [ ] **REC-6** [J/C] Post-processing: series start (override, else lowest-numbered novel — #0.5 first, collections never — ADR-017) / next unread, one card per work, cleaned-copy choice (`prefer_cleaned` + per-search override), simple variety; next-best supply for Read it.
- [ ] **REC-7** [J] Modes: new and continue.
- [ ] **REC-8** [C] Re-run golden queries + measure latency (NFR2).

## Sprint 9 — UI
- [ ] **UI-2** [C] Design tokens + base layout (palette, type, narrow window, reduced motion).
- [ ] **UI-3** [J] Home: ask box + reading nudge.
- [ ] **UI-4** [J/C] Results: editable chips (incl. cleaned), cover grid, cards.
- [ ] **UI-5** [J/C] Card actions: Start reading, Read it, overflow (Not today, Never + reason, Open — safe Open rules).
- [ ] **UI-6** [J] Read it flow (FR83) + undo + event logging.
- [ ] **UI-7** [J/C] Book detail: profile, copies and versions, narrator.
- [ ] **UI-8** [C] Empty, loading, offline, error states; wording check.

## Sprint 10 — Read history *(v1 demo at end)*
- [ ] **TRK-2** [J/C] Bulk read marking: series, sub-series, author (minimal author page); "picked #5 → mark #1–4?".
- [ ] **TRK-3** [C] Tested restore + personal data export (backups run from FND-4).

---

# After v1 *(order and priority set by DEC-2)*

## Sprint 11 — Reading tracking
- [ ] **TRK-1** [C] Taste setup screen (replaces editing the config preferences block).
- [ ] **TRK-4** [J] My reading tabs with counts + progress header.
- [ ] **TRK-5** [J/C] Reading tab: stalled flag, bulk updates, next-visit nudge, didn't-finish reason.
- [ ] **TRK-6** [J] Read tab: sort/filter, edit dates/ratings, back to unread.
- [ ] **TRK-7** [J] TBR tracked in the app only (Q23 — no Libib tag): mark/unmark, TBR tab, "move to library shelf?"; TBR boost in scoring.
- [ ] **TRK-8** [C] Libib update CSV export.
- [ ] **TRK-9** [J] Books read elsewhere: Loan + Want to own + taste contribution (FR99, ADR-022); small Open Library search (reuse PKG-8 if built).

## Sprint 12 — Series
- [ ] **SER-1** [J] Series shelf: spines, sub-series/universe views.
- [ ] **SER-2** [C] Gap detection; complete vs. ongoing.
- [ ] **SER-3** [J/C] Spoiler-safe recap; last-read nudge.
- [ ] **SER-4** [C] Ask about a book you've read.
- [ ] **SER-5** [C] Spoiler-safe blurbs in continue mode.
- [ ] **SER-6** [C] Multiple reading orders + order switcher (if entry-point overrides prove insufficient).

## Sprint 13 — Explore & smarter recommendations
- [ ] **EXP-1** [J] Daily picks (FR60–61), incl. the "sometimes a loved reread" setting (Q13).
- [ ] **EXP-2** [C] More like this; palate cleanser.
- [ ] **EXP-3** [C] Saved searches.
- [ ] **EXP-4** [C] Browse/search: full author pages, narrator.
- [ ] **EXP-5** [C] "What it thinks you like" page.
- [ ] **EXP-6** [C] Custom tags/shelves; backlog views.
- [ ] **EXP-7** [C] Stats; year in books.
- [ ] **EXP-8** [C] Good list / bad list thumbs.
- [ ] **REC-9** [C] Hard requests: contradictions, comparisons, unowned references, vague.
- [ ] **REC-10** [C] Stable results + "Show me others".
- [ ] **REC-11** [C] Offline mode.
- [ ] **REC-12** [C] Taste model from history (loved anchors, didn't-finish, recency) blended with preferences.
- [ ] **REC-13** [C] Scoring extras: hidden-gem boost, fading penalties, wildcard.
- [ ] **REC-14** [J] Reread mode.

## Sprint 14 — Setup screens + v1.1 sources
- [ ] **SET-1** [J] Sources screen incl. Libib tag toggles + "N not on F:" line.
- [ ] **SET-2** [C] Settings screen (incl. prefer_cleaned); idle shutdown; single instance.
- [ ] **SET-3** [C] Activity: problems report, backups, match review entry.
- [ ] **SET-4** [C] First-run wizard.
- [ ] **ING-7** [J] Physical extras: Open Library covers (small lookup; reuse PKG-8 if built), Physical filter chip, shelf location.
- [ ] **ING-8** [J] Second collection: included by default, collection shown on book detail, counts toward taste (ADR-020); Libib-only Audible; "Open in Audible/Chirp" (Q21).
- [ ] **PRF-3** [C] Confidence + text fallback for low-confidence works.
- [ ] **PRF-4** [C] Profile versioning; series summaries.
- [ ] **PRF-5** [J] Profile correction (Override) + share flag.
- [ ] **PRF-6** [J] Shared profile export/import.
- [ ] **UI-9** [C] Dark mode + keyboard shortcuts.

## Sprint 15 — Quality
- [ ] **QA-1** [C] Metrics report: pick rate, finish/rating vs. self-chosen, coverage, variety, already-read rate.
- [ ] **QA-2** [C] Security sweep + security review doc.
- [ ] **QA-3** [C] QA test-plan review; legal/licensing check.

## Sprint 16 — Integrations & release
- [ ] **INT-3** [J] Extract `common/` into a versioned package; adopt in renamer, epub-to-audio, and epub-automation (incl. path-root checks).
- [ ] **INT-1** [C] Convert to audio → epub-to-audio / epub-automation handoff (tools take one EPUB or a folder, not a CSV — Q20; pick the method here).
- [ ] **REL-1** [J] `setup.bat`, README setup guide (incl. Gemini "never enable billing" note), "how to ask" help.
- [ ] **REL-2** [C] Version display, changelog, update path.
- [ ] **REL-3** [C] Family member as first-run test user.
- [ ] **REL-4** [J] Portfolio evidence capture.

---
**Open: 101** · v1 (Sprints 0–10): 51 + 3 gated · after v1: 47
