# Brainstorm and Reviews — 2026-12-07

How epub-recommender's requirements were gathered. The requirements themselves
live in `docs/requirements-design.md`; decisions live in `docs/adr/`.

## 1. Starting idea
"I have ~2,500 EPUBs and can't remember what I own. I want to describe what I'm
looking for — *dry sarcastic humor, not a lot of politics, a good easy read* — and
get recommendations from my own books, with the cover and description, starting at
book #1 of a series."

## 2. How the idea grew
| Topic | Outcome |
|---|---|
| Core flow | LLM "vibe profiles"; mood search; series start logic |
| Read status | Needed for new vs. reread vs. continue; later redesigned as events |
| Market check | BookSeerr, Calibre 8.16 AI, StoryGraph, smaller CLI tools — none cover owned-only mood search, negatives, or series logic |
| Sharing | A family member installs their own copy; profiles shareable |
| Sources | F: private copy, multiple folders, Cleaned versions, AI audio from epub-to-audio |
| Naming check | Non-matching files export to CSV for renamer or epub-to-audio |
| Daily picks | Three: sci-fi, fantasy, mystery/suspense |
| Genre | Soft preference, blends as genre + modifiers, near-misses labeled |
| Libib | Seed for reading history; per-tag inclusion; physical books, Audible, Chirp |
| Physical books | Condition and shelf location (library vs. TBR) |
| My reading | One screen, four tabs with counts; "Didn't finish" instead of DNF |
| Exit | Button that stops everything |
| Read it | One click marks a recommended book read and pulls a new pick in its place |

## 3. Review round 1 (before looking at the data)
| Review | Main contributions |
|---|---|
| Comparative software | Borrowed: more-like-this, standing turn-offs, pace and length, content warnings, surprise-me, browse |
| Feature ideas | Not today / Never, series gap detection, reading-time estimate, commitment size, saved searches |
| Core app features | Settings, logging, migrations, backup/restore, job status, single instance, undo, tests, GitHub release basics |
| UX / design | Editable interpreted chips, screen inventory, first-run flow, empty/error states, consistent wording, visual direction |
| Cyber security | Browser-to-localhost protection, debug mode off, XSS, EPUB archive safety, safe Open, LLM output as untrusted, CSV injection, supply chain |
| Senior software engineer | Spike first; data model (events, stable IDs, partial dates); matching review; LLM predictability; pipeline stages; CLI first; Windows traps; synthetic test library |
| Recommender systems | Query vs. taste blend; taste model; feedback meanings; impression logging; filter-bubble protection; variety; popularity bias; evaluation |

## 4. Data findings (tickets 0.1, 0.2)
- ~5,600 book files on F: (not ~2,500); an estimated 3,500–4,500 distinct works.
- Libib: 3,463 items; physical identified by format tags; condition is its own tag;
  TBR location not recorded; series in `group` + `notes`; reading status nearly empty.
- ~700 `#ZZ` (unknown series position); Cleaned/AI-audio/Chirp folders use their own naming.

## 5. Review round 2 (after the data, the librarian review, and Read it)

### Librarian / cataloger (new)
| Finding | Outcome |
|---|---|
| Versions differ in content (cleaned levels, dramatized audio) | Work → Version → Copy (ADR-016) |
| Many name forms, pen names, placeholder authors | Author authority with roles incl. narrator (ADR-018) |
| Valdemar/Discworld/Mistborn break "start at #01" | Series hierarchy + multiple orders + entry points (ADR-017) |
| Libraries use authority sources | ISFDB (SF/F) → Open Library → Wikidata; terms check first (ADR-018) |
| Free-form genre tags sprawl | Controlled vocabulary; audience juvenile/YA/adult (ADR-019) |
| Readers' advisory already has a framework | Profiles organized by appeal factors (ADR-019) |
| A second folder of books came from another source | Collections as a copy label (ADR-020; later confirmed all Jennifer's books, Q7) |
| Filing rules | Normalization: retailer clutter, articles, Unicode, apostrophes, dashes |

### Senior software engineer (re-run)
| Finding | Outcome |
|---|---|
| Cataloging, not recommending, is now the hardest problem | New **catalog** stage between ingest and enrich; new EPIC 16 |
| Matching quality is unmeasured | Data-quality spike (1.6) + hand-labeled set of ~200 match pairs (1.8) to measure precision/recall and set the auto-accept threshold |
| Matching approach | Normalize → group by author authority → fuzzy title only within an author → confidence; never fuzzy-match across authors |
| External sources may change or disappear | Authority adapters with local cache (16.9); provenance on every fact |
| Per-series profiles don't fit sub-series and universes | Profiles move to per-Work with series summaries (ADR-007 amended); cost is still one-time with preview and cap |
| Scope grew to 125 tickets | Recommend a narrower v1 for ticket 0.4 — see below |

**Proposed v1 slice (decide in 0.4):** Jennifer's collection only — `! eBooks, JM Repo`,
Kobo, Nook, Cleaned, and the Chirp folder. Defer the second collection, Libib-only physical and
Audible copies, and AI-audio linking to v1.1. Keep Read it, taste setup, and bulk
marking in v1 — without them recommendations are mostly already-read books.

### Recommender systems (re-run)
| Finding | Outcome |
|---|---|
| Almost no history → cold start | First-run taste setup and bulk marking promoted to v1 (ADR-021) |
| Most "unread" books are actually read | Read it button; already-read rate metric |
| Read it signal meaning | Mildly positive alone; rating sets strength; never a rejection |
| Cleaned and AI-audio folders hint at engagement | Use them as **setup prompts** ("Have you read these series?"), never as automatic "read" marks |
| Series hierarchy | Recommend sub-series entry points, not book 23 of a universe |
| Second collection | Proposed: excluded from taste. Superseded by Q7: all Jennifer's books, included in taste |
| Replacement chains | Impression log records which card replaced which |

### UX (re-run)
| Finding | Outcome |
|---|---|
| Cards now have many actions | One primary (Start reading), one secondary (Read it), overflow for the rest |
| Read it swap | Keyboard shortcut, screen-reader announcement, reduced-motion respect, Undo |
| Match review could be hundreds of items | Triage: auto-accept high confidence, bulk review, lowest confidence first |
| Bulk marking needs a home | Author page with "I've read everything by this author"; series shelf "Mark all read" |
| Series orders | Order switcher on the series shelf |
| Long first run | Every step skippable; "I'll mark as I go" relies on Read it |
| Collections | Visible as a chip ("+ second collection") in search |

### Security (light re-check)
- Authority sources and bulk dumps: terms, rate limits, caching, imported as data (NFR16).
- Non-EPUB formats follow the same untrusted-file rules, or are skipped (FR137).
- Read it, Undo, and bulk marking go through CSRF + POST like every other change.
- No other new risks.

### Not re-run
Visual design (unchanged); comparative software (unchanged).

## 6. Decisions changed during the session
- Libib-only books: ignored → physical included → per-tag inclusion.
- Read status: single field → dated events.
- Identity: key → stable ID with key as attribute → plus external IDs.
- Model: Work/Copy → Work/Version/Copy.
- Profiles: per series → per work with series summaries.
- Genre tags: free-form → controlled vocabulary.
- Goodreads/StoryGraph import → dropped for Libib.
- Code reuse: shared package chosen over copying.

## 7. Still recommended
Product owner (v1 scope — can be ticket 0.4), QA (test plan), quick
legal/licensing check (now including ISFDB/Open Library terms), and a family member
as a real first-run test user.
