# Design

What is being built and how it fits together. The reasoning behind each choice is in [`adr/`](adr/README.md). Detailed requirements (FR/NFR/user-story IDs) are tracked as [GitHub issues labeled `requirements`](https://github.com/Jinniyah/epub-recommender/issues?q=label%3Arequirements); work items are [issues by milestone](https://github.com/Jinniyah/epub-recommender/milestones).

## Problem

An avid reader owns ~5,600 book files (EPUBs, cleaned copies, AI-generated and purchased audiobooks) plus ~700 physical books tracked in Libib. Choosing the next read means remembering what's there. Existing tools recommend books you *don't* own, or only find "similar to this one." None take a mood request with negatives ("dry humor, not political, an easy read"), start a series at the right book, or span folders, a catalog app, and shelves.

## Goals

- From "I want something with dry humor" to a book in hand in under a minute.
- Never recommend book #4 of an unstarted series, or a book already read.
- Surface forgotten books, especially obscure bundle and indie titles.
- Keep personal data local; send the cloud LLM only book details and the reader's own words of a request or a reason.
- Easy-to-maintain code: simple beats clever.
- Installable from GitHub by one other person, with their own instance.

## Non-goals

Recommending books you don't own · shopping (the wish list only records books) · social features · multi-user accounts · phone or remote access · macOS/Linux · being a reader app · local LLMs (possible later) · full library record formats (MARC, RDA).

## v1 scope

**Open → ask → good pick → Start reading / Read it → next pick.** v1 covers the main collection (ebook, cleaned, and audio folders) plus physical books from Libib, with taste from a config preferences block. It also has a list of books to read next (TBR), a wish list, daily picks, and a page to correct a book's details and ratings. `run.bat demo` opens the app with made-up books in a temporary folder, for anyone who wants to try it. The demo uses the real pages, filters and scoring, but no AI, and none of the reader's own files.

An independent design review found the first plan sound but too large. About a third of v1 was building library-grade infrastructure for data that wouldn't exist until later. v1 was cut under one rule: **build the data model for future features now; defer the features.** Columns for later features exist from the first migration, and the features ship after v1. The taste model, series shelf, setup screens, and a second collection all come later.

Risky assumptions were tested first by throwaway **spikes** (scripts not kept in this repo): data quality and auto-match rate, authority-source coverage, the profile prompt, and the first recommendations, graded by the reader. The result was go, with adjustments ([ADR-011](adr/ADR-011-spike-results.md)). The app will be graded again after it has been in use for a while.

## Architecture

```
  Library folders ──┐
  Libib export (CSV)┼─► ingest ─► catalog ─► enrich ─► recommend ─► web UI (127.0.0.1)
  Audiobook output ─┘     │          │          │           │            │
                          └──────────┴──── SQLite (local, WAL) ◄─────────┘
                                                cloud LLM (profiles, query parse, optional rerank)
```

Each stage is a CLI command; the Flask UI calls the same functions (ADR-001).

| Stage | Does | Key rules |
|---|---|---|
| **Ingest** | Scans configured sources; reads EPUB metadata, covers, audio folders; imports Libib rows. Creates **Copies**. | Scans only read; files are the truth; safe file reading (ADR-002, 008) |
| **Catalog** | Groups copies into **Works**; resolves name and series aliases; sets version columns and series positions. | Stable IDs; matcher with confidence and stored review decisions (ADR-003, 004) |
| **Enrich** | One LLM profile per Work: appeal factors, anchored 0–3 scales, controlled genres. | Schema-validated; cost preview and budget cap (ADR-006) |
| **Recommend** | Filters → score (query + preferences) → optional LLM rerank (off by default) → series entry point, variety. | Honest "why this" from the scores (ADR-007) |
| **Track / UI** | Results with Start reading and Read it; reading events; a page with everything that was read, also elsewhere; a page with every series and its next book; corrections, renaming files to match them, and a CSV to bring them to Libib; Exit. | History as events; secure local server; an OK per book before a rename (ADR-002, 005, 008) |

Shared code (naming parser, normalization, matcher, safe reader, CSV helpers, LLM client) lives in `common/`, which never imports app code (ADR-010).

## Data model (v1)

| Entity | Purpose |
|---|---|
| **Work** | The story. Stable ID, matching key, work type (novel / collection / anthology). Profile and reading history attach here. May have zero copies. |
| **Copy** | A thing you have: file, audio folder, physical book. Format, `version_kind`, `derived_from_copy_id`, collection, narrator, condition, status (present / missing / withdrawn). |
| **Person**, **Series** | Preferred name + aliases. Series add an optional parent, positions, and entry-point overrides. |
| **ReadingEvent** | Started / finished / didn't finish, with a partial or unknown date, rating, reason, and source. Status is derived. |
| **Profile** | Per Work, with model, prompt version, date, and confidence. |
| **Search**, **Feedback** | Each request with its picks, and why a pick didn't fit. What the app learned is worked out from these and the ratings, never stored (ADR-007). |
| **ListItem**, **WishList** | The TBR list and the books in progress, in the reader's order, and the books to buy. |
| **EventLog** | Shown picks and changes, for Undo, evaluation, and a later taste model. |
| **CostLog**, **MatchDecision** | LLM spend per call; manual merge/split decisions that survive re-scans. |

Inferred fields carry a `source` (filename, folder, Libib, LLM, manual); manual wins. What the reader corrects in the app is kept apart, in **Correction**, and put on top at every scan and after every edit (ADR-003).

## Quality attributes

- **Security:** localhost-only server hardened against cross-site requests and DNS rebinding; untrusted files, HTML, and LLM output handled defensively; API key in Windows Credential Manager (ADR-008).
- **Privacy:** ratings, dates and reading status never leave the PC. For a book that the reader adds as read elsewhere, the title, author and series are sent too, unless they untick that. Nothing copyrighted or personal is committed; test data is synthetic.
- **Performance:** search under 5 s, Read it swap under 1 s, at ≥ 6,000 copies / 5,000 works.
- **Reliability:** startup backups with a tested restore; resumable jobs; a problems report instead of crashes.
- **Testing:** 80% coverage gate, with tests named after the rule they protect. Recommendation quality is measured with graded golden queries, not unit coverage. See [`conventions.md`](conventions.md).

## UX direction

Colorful and fun, like a library's pages for children, but professional and calm enough to read: one light green background on every page, white boxes, and color in the covers, the scores and small drawings. One stylesheet holds the whole look.

Cards lead with **Start reading**, then **Read it** (marks the pick as read and swaps in the next best), then **Add to TBR**; everything else sits in a **More** menu. The app shows a book's file in its folder but never opens it, because reading happens on another device. **Home** is one press away on every page, every step has a way forward and back, and every change has an Undo. The interpreted request appears as editable chips. Accessible by default: focus states, contrast, reduced motion, and screen-reader announcements for every message.
