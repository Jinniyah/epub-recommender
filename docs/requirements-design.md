# epub-recommender — Requirements & Design
*What is being built (the "why" is in `docs/adr/`). Read on demand when a ticket cites an FR/NFR ID.
[J] Jennifer asked · [C] Claude suggested. What's in v1 vs. later is decided in `docs/backlog.md` (ADR-023).*

---

## 1. Overview

epub-recommender lets an avid reader describe what she's in the mood for in
plain English and get recommendations from books she already owns — across
EPUB folders, cleaned copies, AI-converted audiobooks, Chirp audiobooks, and
physical books tracked in Libib. Each recommendation shows the cover, a
description, and a short reason. Series start at the right book. Reading is
tracked as a dated history so the app can offer something new, the next book in
a series, or (later) a favorite to reread.

**Scale:** ~5,600 book files + 3,463 Libib items; an estimated 3,500–4,500
distinct works. Reading history in Libib is nearly empty. Details: `data-profile.md`.

## 2. Goals / Non-Goals

**Goals**
- From "I want something with dry humor" to a book in hand in under a minute.
- Never recommend book #4 of a series you haven't started, or a book you've already read.
- Surface forgotten books — especially obscure Humble Bundle and indie titles.
- Keep personal data local; send the cloud LLM only what it needs.
- Easy-to-maintain code: simple beats clever (ADR-023).
- Installable from GitHub by one other person (a family member) with their own copy.

**Non-Goals**
- Recommending books you don't own (borrowed books inform taste only — FR99); shopping or store integration.
- Social features, public lists, reading challenges.
- Multi-user accounts in one install (each person runs their own instance; Q15).
- Phone/remote access — PC only (Q10).
- macOS/Linux support — Windows only (Q16).
- A reader app. The app opens books in your existing reader.
- Local embeddings / offline LLM (possible later).
- Full library record formats (MARC, RDA). We borrow the model and authority practices only.

## 3. Personas

- **Jennifer (primary):** ~5,600 book files plus physical books. Loves fantasy and
  sci-fi with dry, sarcastic humor; bounces off heavy politics and slapstick-silly.
  Listens to a lot of audiobooks; also borrows from the public library app.
  Has read far more than she has recorded. Technical.
- **Family member (secondary):** same library via shared OneDrive; their own instance on
  their own Windows PC, with their own reading history and tastes.
- **Other GitHub users (tertiary):** advised to adopt the epub-renamer naming convention.

A second collection (a separate folder of Jennifer's books) joins after v1 and counts like any other book (FR136).

## 4. User Stories

| ID | Story | Src |
|---|---|---|
| US1 | Type a mood ("dry sarcastic humor, not a lot of politics, easy read") → 5–6 owned books with cover, description, and why | J |
| US2 | See the request as editable chips; adjust without retyping | C |
| US3 | Ask for something new, to continue a series, or (later) a reread | J |
| US4 | Series show their entry point or next unread book; link to the series with a spoiler-safe recap (later) | J |
| US5 | Ask for a genre or blend; near-misses allowed and labeled | J |
| US6 | Choose digital, physical, or audio | J |
| US7 | Three daily picks: sci-fi, fantasy, mystery/suspense | J |
| US8 | Track reading: Start reading / Finished / Didn't finish; lists with counts | J |
| US9 | Set up library folders and the Libib export | J |
| US10 | Export badly named files to a CSV list so I can run the renamer or epub-to-audio on them myself | J |
| US11 | Exit button that stops everything | J |
| US12 | A family member installs their own copy; profiles optionally shared | J |
| US13 | Correct a wrong profile; optionally share the fix | C |
| US14 | Not today / Never to teach it what I don't want | C |
| US15 | "Read it": mark a pick read and get a new one in its place; Loved + series → next book | J |
| US16 | Tell it my tastes on day one (config preferences in v1; setup screen later) | C |
| US17 | Mark lots of books read quickly (series, author) | C |
| US18 | Log a book I borrowed or read elsewhere so it shapes my taste; flag "Want to own" | J |

## 5. Functional Requirements

### 5.1 Library & sources
| ID | Requirement | Src |
|---|---|---|
| FR1 | Sources: folder or Libib export; label, type (ebook/audiobook/physical catalog), role (normal/cleaned/audio output/audiobook — role decides which copy is preferred), layout (file/folder per book), collection, enabled, scan status | J |
| FR2 | Library root `F:\! OneDrive Backup`; `! eBooks, Software` and `! eBooks, JM Repo\! To Convert to Audio` excluded (Q26); per-source skip patterns — Cleaned: `_cln_ERROR` files and the `Originals` subfolder (Q25); non-book files skipped | J |
| FR3 | Incremental scans; blurb and cover from EPUBs; placeholder cover otherwise | C |
| FR4 | Naming check: counts + CSV list in the renamer's plan format (UTF-8 BOM, guessed metadata, reason). Reference only — Jennifer moves the files herself (Q20) | J |
| FR5 | One card per work with all its copies | J |
| FR6 | Libib inclusion per tag; skip `deleted`/`removed` (withdrawn); physical = format tags | J |
| FR7 | Physical copies imported from Libib (format, condition). Later: Open Library covers, Physical filter, shelf location | J |
| FR8 | Matching with confidence; review via CSV round-trip or simple screen (per SPK-6); decisions survive re-scans | C |
| FR9 | Omnibus "Found in:" hints recorded. Anthologies and short-story collections are a work type, left out of results unless the request asks for short stories or anthologies (Q14). Aggregate modeling only if needed later | J |
| FR10 | Moved/renamed files keep history; deleted → missing; withdrawn never recommended | C |
| FR11 | "Libib has N books not found on F:" with link to the reconcile report (later) | C |
| FR12 | `#ZZ` = in a series, position unknown (Q24); positions filled from Libib + filenames (authorities only if SPK-3 says needed); never #01 | C |
| FR13 | Non-standard naming (Cleaned, AI audio, Chirp) handled by normalization + alias lists | C |

### 5.2 Vibe profiles
| ID | Requirement | Src |
|---|---|---|
| FR20 | One LLM profile per work, shared by its copies; series summaries later | J |
| FR21 | Appeal-factor fields (pacing, characterization, story line, tone/frame, language/style) + humor, politics, reading weight, profanity, content warnings, setting, length, commitment size, changes over time | J/C |
| FR22 | Genre/subgenre/audience from controlled vocabularies; feels-like genre; work type (novel / collection / anthology — FR9); nonfiction subject, narrative vs. reference, depth; don't-recommend flag | J/C |
| FR23 | 0–3 scales anchored with library books | C |
| FR24 | Confidence; low-confidence works profiled from text (later) | C |
| FR25 | Manual corrections survive re-enrichment; optional share (later) | J |
| FR26 | Profile versioning (later) | C |
| FR27 | Cost preview, monthly budget cap (handles $0 free-tier providers); resumable by profiling works without a current profile | C |
| FR28 | Shared profile export/import keyed by matching key (external IDs if they exist); mine > shared > raw (later) | J |

### 5.3 Search & recommendation
| ID | Requirement | Src |
|---|---|---|
| FR40 | Plain-English mood search incl. negatives | J |
| FR41 | Interpreted request as editable chips | C |
| FR42 | Modes new / continue (v1); reread later; toggle when ambiguous | J |
| FR43 | Genre via text or chips; blends = genre + modifiers; near-misses ranked lower and labeled | J |
| FR44 | Format filter: Any / Digital / Audio (v1); Physical later | J |
| FR45 | Standing turn-offs. Cleaned copies: a global setting (`prefer_cleaned`) with a per-search override (Q12). One cleaned version only — no cleaning levels | J |
| FR46 | Personal fit: v1 = preferences + loved books from config; later = taste model from history (owned collection + books read elsewhere), Read it ratings, recency | C |
| FR47 | Query match + personal fit blend; request dominates when asked | C |
| FR48 | Variety: 1 per series, 1–2 per author (v1); subgenre spread, genre proportion (later) | C |
| FR49 | Labeled wildcard; soft fading penalties; several signals before generalizing (later) | C |
| FR50 | Hidden-gem boost; coverage tracking (later) | C |
| FR51 | Continue = series momentum (v1); reread = loved × time since read × mood (later) | C |
| FR52 | Contradictions, comparisons, unowned references, vague → taste (later) | C |
| FR53 | Stable results; "Show me others" (later) | C |
| FR54 | More like this, palate cleanser, saved searches, browse/search, TBR boost/filter (later) | C |
| FR55 | Offline mode (later) | C |
| FR56 | Second collection included in results by default; book detail shows each copy's collection (later, Q7). No collection filter | J |
| FR57 | Narrator shown; AI vs. human narration | C |

### 5.4 Daily picks *(later)*
| ID | Requirement | Src |
|---|---|---|
| FR60 | Three slots (sci-fi, fantasy, mystery/suspense) as configurable saved queries; a setting lets a slot sometimes be a labeled loved reread (Q13) | J |
| FR61 | Primary-genre slot only; no duplicates per day; stable all day; reroll; no repeats until pool used; variety across days | C |

### 5.5 Series
| ID | Requirement | Src |
|---|---|---|
| FR70 | Start at the entry-point override, else the lowest-numbered position (a #0.5 prequel comes first — Q11, ADR-017), or the next unread | J |
| FR71 | Series shelf; physical copies count as owned (later) | J/C |
| FR72 | Gap detection; complete vs. ongoing (later) | C |
| FR73 | Spoiler-safe recap from EPUBs (LLM fallback labeled) (later) | J/C |
| FR74 | Ask about a book; spoiler-safe blurbs in continue mode (later) | C |
| FR75 | Picking #5 offers to mark #1–4 read | C |
| FR76 | Series parent (universe → sub-series) + entry-point overrides (v1); multiple reading orders + switcher (later, if needed) | C |

### 5.6 Result cards
| ID | Requirement | Src |
|---|---|---|
| FR80 | Cover, blurb, why-this, genre tags, format badges, series link, reading time, commitment size | J/C |
| FR81 | Primary Start reading; secondary Read it; overflow: Not today, Never (reason), Open. Later: Open in Audible/Chirp (Q21), Convert to audio | J/C |
| FR83 | Read it: finished event (date unknown) → swap in next-best → Undo; optional Loved/Fine/Not for me; Loved + series → next unread in series; "Read the whole series?"; works wherever cards appear | J |
| FR84 | Copies/versions shown on detail (Original · Cleaned · Dramatized audio…) | C |
| FR85 | Reduced motion; swap announced to screen readers. Shortcuts later | C |

### 5.7 Reading tracking
| ID | Requirement | Src |
|---|---|---|
| FR90 | Reading history = dated events (partial/unknown dates); status derived | C |
| FR91 | Seed from Libib (Abandoned → Didn't finish); app is master; optional Libib update CSV (later) | J |
| FR92 | My reading: Reading / Read / Didn't finish / TBR tabs with counts + progress header (later) | J |
| FR93 | Stalled flag; bulk updates; next-visit nudge; didn't-finish reason (later) | J/C |
| FR94 | TBR tracked in the app only — not in Libib (Q23); "move to library shelf?" (later) | J |
| FR95 | Undo for single and bulk actions | J/C |
| FR96 | Custom tags/shelves, backlog views, stats, year in books (later) | C |
| FR97 | Day-one taste: config preferences block (v1); setup screen with "Have you read these series?" hints (later) | C |
| FR98 | Bulk read marking: series, sub-series, author | C |
| FR99 | Books read elsewhere: add via search → Reading/Finished + rating; optional loan source/dates; counted in taste, stats, series progress; never recommended; Want to own list + CSV (later, ADR-022) | J |

### 5.8 Feedback & evaluation
| ID | Requirement | Src |
|---|---|---|
| FR100 | Event log from day one: impressions (position, request, scoring version, replacement chains) + feedback | C |
| FR101 | Good list / bad list thumbs (later) | C |
| FR102 | Golden queries (0/1/2) and leave-one-out | C |
| FR103 | Metrics: pick rate, finish/rating vs. self-chosen, coverage, variety, already-read rate (later) | C |

### 5.9 App shell
| ID | Requirement | Src |
|---|---|---|
| FR110 | v1 screens: Home, Results, Book detail, minimal Author page, Shut down. Later: Series shelf, My reading, Browse, What it thinks you like, Sources, Settings, Activity, First run | C |
| FR111 | First-run wizard (later); v1 runs scan → catalog → enrichment from the CLI | C |
| FR112 | Settings screen (later); v1 uses the config file | C |
| FR113 | Exit on every page: full shutdown, "off" page. Idle shutdown + single instance later | J |
| FR114 | Activity: problems report, backups (later; v1 writes them to files) | C |

### 5.10 Integrations *(later)*
| ID | Requirement | Src |
|---|---|---|
| FR120 | Convert to audio → epub-to-audio handoff. The tools take one EPUB or a folder, not a CSV (Q20), so INT-1 decides the method | C |
| FR122 | Libib update CSV export | C |

*(FR121 "naming-check CSV runnable by the tools" removed 2026-12-08: the tools don't read CSV lists, and Jennifer moves files herself — Q20.)*

### 5.11 Cataloging
| ID | Requirement | Src |
|---|---|---|
| FR130 | Work → Copy; version is columns on Copy (`version_kind`, `derived_from_copy_id`); a Work may have zero copies. AI audio copies don't record which EPUB version they came from (Q19) | C |
| FR131 | Copy: format, path/Libib ID, condition, collection, narrator, acquisition, date added, signed, status (present/missing/withdrawn) | C |
| FR132 | People: preferred name + aliases (pen names included), editable as CSV | C |
| FR133 | Series: preferred name + aliases, optional parent, one position, entry-point override | C |
| FR134 | External IDs (ISFDB, Open Library, Wikidata) — only if SPK-3 shows they're needed | C |
| FR135 | Normalization: retailer clutter, leading articles, Unicode NFC, apostrophes, dashes | C |
| FR136 | Collections: column on Copy from v1 = store account per source (Kindle, Kobo, Nook, Chirp…), shown on book detail; second collection + detail line later; all collections feed taste | J/C |
| FR137 | Non-EPUB formats: metadata-only or skip | C |
| FR138 | Inferred fields carry a `source` column (filename, folder, Libib, LLM, manual); manual wins | C |

## 6. Non-Functional Requirements

| ID | Requirement | Src |
|---|---|---|
| NFR1 | Python; Windows only (Q16); local web page with Flask + waitress (ADR-024); minimal .bat launcher; CLI-first stages | J |
| NFR2 | Search < 5 s; Read it swap < 1 s; measured | C |
| NFR3 | 127.0.0.1 only (PC only — Q10); Host check; Origin check on POST; launch token required as a header; no debug | C |
| NFR4 | Sanitize untrusted HTML (`nh3`); autoescape; strict CSP | C |
| NFR5 | Book-file safety: zip-bomb caps, no extraction, defusedxml, Pillow limits — all formats | C |
| NFR6 | API key in Windows Credential Manager; redacted | C |
| NFR7 | SQLite WAL, local only; numbered SQL migrations (`PRAGMA user_version`) | C |
| NFR8 | Startup backup (SQLite backup API, keep last N); tested restore; personal data export | C |
| NFR9 | CSV: UTF-8 BOM, formula escaping | C |
| NFR10 | Long paths (215 chars measured), Unicode, `!` in paths; skip in-progress files | C |
| NFR11 | Pinned deps, pip-audit, Dependabot, secret scanning; no admin; no auto-update | C |
| NFR12 | Resumable jobs; retry with backoff; problems report instead of crashes | C |
| NFR13 | Cached thumbnails; paged results | C |
| NFR14 | Nothing copyrighted or personal in the repo; synthetic test data | C |
| NFR15 | Accessible: focus, contrast, narrow window, reduced motion, screen-reader announcements; dark mode + shortcuts later | C |
| NFR16 | Authority sources (if built): terms checked, rate-limited, cached | C |
| NFR17 | Scale: ≥ 6,000 copies / 5,000 works | C |
| NFR18 | Tests: 80% coverage gate, and tests must protect real rules (see conventions.md) | J |
| NFR19 | LLM provider (OpenAI or Gemini) and model set in config; client ported from epub-automation (ADR-025) | J |

## 7. Data Model (v1)

| Entity | Notes |
|---|---|
| Work | The story. Stable ID; matching key; work type (novel/collection/anthology); profile and reading history attach here. May have zero copies. |
| Copy | A thing you have: file(s), Chirp title, physical book. Format; version columns (`version_kind`, `derived_from_copy_id`); collection; narrator; condition; path/Libib ID; status (present/missing/withdrawn); `source` on inferred fields. |
| Person | Preferred name + aliases (incl. pen names). Seeded/edited via CSV. |
| Series | Preferred name + aliases; optional parent; Work position; entry-point override. |
| ReadingEvent | started / finished / didn't finish; partial or unknown date; reason; rating; source. |
| Profile | Per Work; model, prompt version, date, confidence. |
| EventLog | Impressions (position, request, scoring version, replacement chains) + feedback (Not today, Never, reroll). |
| CostLog | Per-call LLM cost. |
| MatchDecision | Manual merge/split decisions. |

Later, when their features arrive: Override (PRF-5), Loan + WantToOwn (TRK-9), TBR (TRK-7), external IDs (CAT-3, gated), multiple series orders (SER-6), Aggregate (if omnibus handling needs it).

## 8. Architecture

Five stages, each runnable from the CLI: **ingest → catalog → enrich → recommend → track/UI**.
Shared code lives in `src/.../common/` (never imports app code) and is extracted into a
package once another tool adopts it (INT-3). SQLite (WAL), local only. Web layer: Flask
served by waitress (ADR-024). LLM client: ported from epub-automation (ADR-025).

v1 recommendation pipeline (ADR-008/023): hard filters (owned copy present, format, status,
mode, collections/anthologies unless asked) → score (query match + config preferences, genre soft boost) → LLM rerank of top
20–40 → post-processing (entry point / next unread, one card per work, simple variety).

## 9. UX direction (draft)

- Quiet interface so covers carry the color; the series shelf (spines) is the one bold element.
- Palette: Ink `#1F2A44`, Page `#F6F7F9`, Shelf `#8A6F55`, Lamp `#E3A72F`, Faded `#AEB6C2`.
- Type: Literata (titles), Atkinson Hyperlegible (everything else).
- Left-aligned cover grid, no boxed cards; format badges as icons.
- Card hierarchy: primary Start reading, secondary Read it, rest in overflow.
- Wording rules: `conventions.md`.

Review history: `brainstorm/2026-12-07-brainstorm-and-reviews.md`, ADR-023. ADR index: `adr/README.md`.
