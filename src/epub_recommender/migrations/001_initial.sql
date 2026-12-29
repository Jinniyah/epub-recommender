-- Works and copies (ADR-003). Never edit an applied migration: add a new one (ADR-009).

-- Where an inferred value came from. Only a person's own correction ('manual') is never overwritten.
CREATE TABLE info_source (name TEXT PRIMARY KEY) STRICT, WITHOUT ROWID;
INSERT INTO info_source VALUES ('filename'), ('folder'), ('file'), ('libib'), ('authority'), ('llm'), ('manual');

-- The story. Profiles and reading history belong to it. A work can have no copies: a book read elsewhere.
CREATE TABLE work (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reused, so history can't move to another book
    title            TEXT NOT NULL CHECK (title <> ''),
    title_source     TEXT NOT NULL REFERENCES info_source(name),
    author_key       TEXT,           -- with title_key: finds the work for a new copy. They change when a name is
    title_key        TEXT NOT NULL,  -- corrected, so they never identify the work. No author means no matching.
    work_type        TEXT CHECK (work_type IN ('novel', 'collection', 'anthology')),  -- NULL: not known yet
    work_type_source TEXT REFERENCES info_source(name),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
CREATE INDEX work_by_key ON work(author_key, title_key);

-- One thing you have: a file, an audiobook folder or a physical book.
CREATE TABLE copy (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id              INTEGER REFERENCES work(id),  -- NULL until cataloged
    medium               TEXT NOT NULL CHECK (medium IN ('ebook', 'audiobook', 'physical')),
    format               TEXT,  -- 'epub', 'm4a', 'paperback'
    collection           TEXT NOT NULL,
    source_label         TEXT,  -- the [[sources]] entry it was scanned from
    path                 TEXT COLLATE NOCASE UNIQUE,  -- inside the library root, so moving the root breaks nothing
    libib_id             TEXT UNIQUE,
    status               TEXT NOT NULL DEFAULT 'present' CHECK (status IN ('present', 'missing', 'withdrawn')),

    -- What the copy says about itself, before cataloging.
    title                TEXT,
    title_source         TEXT REFERENCES info_source(name),
    author               TEXT,
    author_source        TEXT REFERENCES info_source(name),
    series               TEXT,
    series_number        REAL,  -- NULL with a series: position unknown (#ZZ), never first
    series_last_number   REAL,  -- the end of a range such as #01-03
    series_source        TEXT REFERENCES info_source(name),
    order_code           TEXT,  -- reading-order prefix: 'AB' and 1 for "AB01 - "
    order_number         REAL,

    version_kind         TEXT NOT NULL DEFAULT 'original'
                         CHECK (version_kind IN ('original', 'cleaned', 'dramatized', 'abridged', 'translated')),
    version_source       TEXT REFERENCES info_source(name),
    derived_from_copy_id INTEGER REFERENCES copy(id) ON DELETE SET NULL,
    narrator             TEXT,
    narrator_source      TEXT REFERENCES info_source(name),
    condition            TEXT,
    acquired             TEXT,
    added_on             TEXT,
    signed               INTEGER NOT NULL DEFAULT 0 CHECK (signed IN (0, 1)),

    CHECK (path IS NOT NULL OR libib_id IS NOT NULL),
    CHECK (series IS NOT NULL OR (series_number IS NULL AND series_last_number IS NULL)),
    CHECK (derived_from_copy_id <> id)
) STRICT;
CREATE INDEX copy_by_work ON copy(work_id);
