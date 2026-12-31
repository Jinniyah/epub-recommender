-- A description found outside the library, for a book that has none in its files or in Libib (ADR-011).
-- It has its own table because a scan writes the blurb of a copy again.
CREATE TABLE work_description (
    work_id      INTEGER PRIMARY KEY REFERENCES work(id) ON DELETE CASCADE,
    source       TEXT NOT NULL CHECK (source <> ''),  -- 'Open Library'
    source_key   TEXT,                                -- the record it comes from
    text         TEXT CHECK (text <> ''),             -- plain text. NULL: looked up and not found, so it isn't asked again
    looked_up_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
