-- Books that the reader read without owning them, such as from a library (TRK-9). They are works without copies (ADR-003).
-- A row stays when the book is bought later. The series is as typed: a scan works out the place from it, as from a file name.
CREATE TABLE read_elsewhere (
    work_id       INTEGER PRIMARY KEY REFERENCES work(id) ON DELETE CASCADE,
    came_from     TEXT NOT NULL DEFAULT '',  -- as typed, such as 'library'
    series        TEXT CHECK (series <> ''),
    series_number REAL CHECK (series_number IS NULL OR series IS NOT NULL),
    added_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
