# Real-data profile (measured 2026-12-07; Cleaned folder renamed + re-checked 2026-12-08)
# Read when touching ingest, catalog, or Libib import. Counts and vocabulary only — no personal records.

## Libib export (3,463 items, July 2026; 30 columns, all `item_type=book`)
- **Physical** = any of `paperback`, `hardback`, `hardcover`, `spiral bound`, `paperback - new` (no `physical` tag). 685 active.
- **Condition tags:** `new`, `used`, `used - like new`, `used - good condition`, `used - fair condition`, `used - poor condition`, `used-bad condition`.
- **Withdrawn:** `deleted` / `removed` (238) → keep as withdrawn, never recommend.
- **Other tags:** `digital` 2,102 · `kindle` 1,937 · `audiobook` 510 · `chirp` 496 · `nook` 147 · `kobo` 54 · `audible` 18 · `google` 11 · `mp3` 7 · `humblebundle` 7 · `bn` 6 · `signed` 1. 46 items untagged.
- **Series:** `group` = series name (1,249 items, 36%); `notes` = number, usually "Series 01" or "Series Book 3" (~970). Notes also hold "Found in: …" (omnibus source) and personal flags.
- **length** = page count for everything, including audiobooks. No durations.
- **Reading data:** 34 statuses (values have a leading space: Completed 28, Abandoned 2, In progress 2, Not begun 2), 19 ratings, 5 began/completed dates.
- **TBR:** not in Libib, and won't be added. TBR is tracked in the app only (Q23 → TRK-7).
- Descriptions 97% (plain text); ISBN-13 93%.

## F: library (`F:\! OneDrive Backup`)
| Folder | Contents | Naming match | Notes |
|---|---|---|---|
| `! eBooks, JM Repo` | 1,858 top level + 922 in `Humble Collections` (18 subfolders) + 2 in `! To Convert to Audio` | 99% | ~370 `#ZZ`; a few `.azw`/`.azw3`/`.mobi`; Humble has a few non-book PDFs. `! To Convert to Audio` is skipped (Q26). |
| `! eBooks, Family Repo` (second collection) | 2,000+ (listing capped) | 99% | ~313 `#ZZ`; some `.azw3`, `.htmlz`, `.zip` |
| `! eBooks Kobo, JM Repo` | ~185 EPUBs | ~100% | many `#ZZ`; straight vs. curly apostrophe duplicates in series names |
| `! eBooks Nook, JM Repo` | 15 EPUBs | ~85% | two omnibus files |
| `! eBooks, Cleaned` | ~200 EPUBs (+ a few corrupted, a few backups) | 100% (with prefix) | Renamed 2026-12-08; details below |
| `! aBooks AI` | 32 books, folder per book, 1,968 MP3 chapters | 100% | Alex Verus folders list author as "Benedict, Jacka" |
| `! aBooks Chirp, JM Repo` | ~405 books, folder per book, `.m4a` + 2 rename-report CSVs | 100% | author typos ("Brdiget", "KIim", "islington", "Guin, Ursula K Le"); some "[Dramatized Adaptation]" titles |

### `! eBooks, Cleaned` in detail (renamed and re-checked 2026-12-08)
*Patterns only. Examples below are made up — they show the shape, not real files.*
- **Rule (Jennifer):** everything in this folder has been processed. Cleaned status comes from the folder, never from the filename.
- **Layout:** ~17 `Series - <name>, <author>` folders + a few loose files at the top level. Some folder names are misspelled or reversed, so series and author come from the filename, never the folder name.
- **Naming (one pattern):** `[<prefix> - ]Last, First — Series #NN — Title.epub`, or `[<prefix> - ]Last, First — Title.epub` for standalones. No `_nodrm`/`_cln` suffixes.
  - **Prefix** = Jennifer's reading order, optional. It always ends in a number or number range, with or without a space: `AB01`, `CD 00`, `Short Name 01`, `Name 01-03`, `X28`. Parse it before the author (PKG-2): the renamer's own pattern would read `AB01 - Doe` as the last name.
  - **Prefix vs. series number can differ on purpose:** `X28 - Doe, Jane — Sub-series #01 — Title` (prefix = universe order, `#NN` = sub-series number); `CD 02 - Doe, Jane — Series #01 — Title` (prefix counts a prequel novella). The prefix is the reading order (CAT-2); `#NN` is the published number.
  - **Ranges:** omnibuses use `#01-03`. An omnibus with unknown contents uses `#ZZ`.
  - **#00:** prequel novellas can be `#00`.
- **Skipped (Q25):** `_cln_ERROR` = corrupted, to be replaced (a handful of files; they keep the suffix until replaced). Listed in the problems report as "corrupted — replace." `Originals` subfolders = pre-clean backups.
- **Extra-cleaned duplicates:** one series has a subfolder of more strictly cleaned copies with the same filenames as the parent. Only one cleaned version is tracked, so it's listed in `skip_dirs` and skipped.
- **Collections numbered as series entries:** a story collection can sit at `#00`/prefix `00` at the start of a series folder. The collection rule (Q14) wins over lowest-number-first (Q11) — see ADR-017.
- **Standalones in a universe:** some universe novels have no series in the name; the folder + prefix place them in the universe.
- **Co-written books** may be filed under the main author to keep a series together.

### General
- `#ZZ` in filenames = in a series, position unknown (confirmed, Q24). ~700 files.
- Longest full path: 215 characters (Chirp).
- Name variants seen: "Le Guin, Ursula" / "LeGuin, Ursula" / "Guin, Ursula K Le"; "Leaphorn & Chee" / "Leaphorn—Chee"; "Heralds of Valdemar" / "The Heralds of Valdemar"; "Last Herald-Mage" / "Last Herald Mage"; "Unknown, Unknown"; "Collected Authors, Unknown".

## Sister tools (checked 2026-12-08, DEC-1)
- **Audio tags** (epub-to-audio and its epub-automation port): title, artist, album, track, cover only. No source-version tag. The app doesn't track which EPUB version an audiobook came from (Q19).
- **Batch input:** epub-to-audio takes one EPUB per run; epub-automation's CLI takes a folder (top level only). Neither reads a CSV list. The naming-check CSV is for Jennifer's reference; she moves files herself (Q20).
- **LLM client:** see ADR-025.
