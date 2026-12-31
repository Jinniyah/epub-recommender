-- Books the reader would like to own (TRK-10). They aren't works, so nothing here can ever be recommended.
CREATE TABLE wish_list (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT CHECK (title <> ''),            -- NULL: only its place in a series is known
    author        TEXT NOT NULL DEFAULT '',            -- as typed, or as 'Ann Doe'
    series_id     INTEGER REFERENCES series(id),
    series_number REAL,
    already_read  INTEGER NOT NULL DEFAULT 0 CHECK (already_read IN (0, 1)),  -- elsewhere, such as from a library
    place         INTEGER NOT NULL,                    -- in the reader's own order, from 1
    added_on      TEXT NOT NULL,
    taken_off     INTEGER NOT NULL DEFAULT 0 CHECK (taken_off IN (0, 1)),  -- kept, so it can be undone
    CHECK ((series_id IS NULL) = (series_number IS NULL)),
    CHECK (title IS NOT NULL OR series_id IS NOT NULL)
) STRICT;
