# Data profile

Measured facts about the real library and Libib export, gathered before design (December 2026). Counts and patterns only; no personal records. Read this when touching ingest, catalog, or the Libib import. Example filenames below are made up.

## Libib export (3,463 items, 30 columns)

Measured before design. The export has grown since (3,672 items on 2026-12-29).

- **Physical** = any of the tags `paperback`, `hardback`, `hardcover`, `spiral bound`, `paperback - new` (there is no `physical` tag). 685 active.
- **Condition tags:** `new`, `used`, and five `used - …` variants.
- **Withdrawn:** `deleted` / `removed` (238). Kept as withdrawn and never recommended.
- **Other tags:** digital 2,102 · kindle 1,937 · audiobook 510 · chirp 496 · nook 147 · kobo 54 · audible 18 · a few others. 46 items untagged.
- **Series:** `group` holds the series name (36% of items); `notes` holds the number, usually "Series 01" or "Series Book 3", and sometimes "Found in: …" (omnibus source).
- **length** is a page count for everything, including audiobooks.
- **Reading data is nearly empty:** 34 statuses (values have a leading space), 19 ratings, 5 dates. This drives the cold-start design (ADR-005).
- Descriptions 97% (plain text); ISBN-13 93%.

## Library folders

| Source | Contents | Naming match | Notes |
|---|---|---|---|
| Main ebooks | ~2,780 (incl. 922 in bundle subfolders) | 99% | ~370 `#ZZ`; a few `.azw`/`.azw3`/`.mobi`; some non-book PDFs |
| Second collection | 2,000+ | 99% | ~313 `#ZZ`; some `.azw3`, `.htmlz`, `.zip`. After v1 |
| Kobo | ~185 EPUBs | ~100% | straight vs. curly apostrophe duplicates in series names |
| Nook | 15 EPUBs | ~85% | two omnibus files |
| Cleaned | ~200 EPUBs | 100% | see below |
| AI audio | 32 books, folder per book, ~2,000 MP3 chapters | 100% | some folders list author as "Last, First" reversed |
| Purchased audio | ~405 books, folder per book, `.m4a` | 100% | author typos; some "[Dramatized Adaptation]" titles |

Standard naming (epub-renamer): `Last, First — Series #NN — Title.epub`, or `Last, First — Title.epub` for standalones.

### Cleaned folder

- Everything in it is a cleaned copy. Cleaned status comes from the folder, never the filename.
- ~17 series subfolders plus loose files. Some folder names are misspelled or reversed, so author and series come from the filename.
- Filenames may start with an optional **reading-order prefix**: `[<prefix> - ]Last, First — Series #NN — Title.epub`. The prefix always ends in a number or range, with or without a space (`AB01`, `CD 00`, `Short Name 01`, `Name 01-03`, `X28`). It must be parsed before the author, or `AB01 - Doe` reads as a surname.
- **Prefix and series number can differ on purpose:** the prefix is the reading order across a universe; `#NN` is the published number in a sub-series.
- Omnibuses use ranges (`#01-03`); an omnibus with unknown contents uses `#ZZ`; prequel novellas can be `#00`.
- Skipped: files with `_cln_ERROR` (failed cleans, listed in the problems report), `Originals` subfolders (pre-clean backups), and one subfolder of stricter duplicates (only one cleaned version is tracked).
- A story collection can sit at `#00` at the start of a series. Collections are never a series start (ADR-004).
- Some universe novels have no series in the name; folder + prefix place them.

### Audiobook files

- Purchased audio: the author is the artist. About a quarter name the narrator, as album artist, composer or in the comment, often as "Narrated by …". No covers inside.
- AI audio: no narrator; about half have a cover.
- A chapter can be a failed download: a file of ~150 bytes with an XML error message.

### Across all sources

- Inside the files: 99% of ebooks have a usable cover but only 22% have a description, so most blurbs come from Libib.
- `#ZZ` = in a series, position unknown. ~700 files.
- Longest full path: 215 characters.
- Name variants seen: "Le Guin, Ursula" / "LeGuin, Ursula" / "Guin, Ursula K Le"; "Heralds of Valdemar" / "The Heralds of Valdemar"; "Last Herald-Mage" / "Last Herald Mage"; placeholders like "Unknown, Unknown".

## Sister tools

- **Audio tags** written by epub-to-audio: title, artist, album, track, cover. No source-version tag, so the app doesn't track which EPUB an audiobook came from.
- **Batch input:** epub-to-audio takes one EPUB; epub-automation takes a folder. Neither reads a CSV list, so the naming-check CSV is a reference for manual follow-up.
