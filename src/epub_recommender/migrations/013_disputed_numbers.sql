-- The copies of one book can disagree about its number. Each number is then a suggestion of its own, so one service
-- (here 'Your copies') can have more than one row for a work. Only the primary key changes.
CREATE TABLE new_number_suggestion (
    id           INTEGER PRIMARY KEY,
    work_id      INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    service      TEXT NOT NULL CHECK (service <> ''),  -- 'ISFDB', 'Wikidata' or 'Your copies'
    series_name  TEXT,  -- as the source has it: it can be the universe instead of the series
    number       REAL,
    accepted     INTEGER CHECK (accepted IN (0, 1)),  -- NULL: not answered yet
    looked_up_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (work_id, service, number),
    CHECK (accepted IS NULL OR number IS NOT NULL)
) STRICT;
INSERT INTO new_number_suggestion (work_id, service, series_name, number, accepted, looked_up_at)
    SELECT work_id, service, series_name, number, accepted, looked_up_at FROM number_suggestion;
DROP TABLE number_suggestion;
ALTER TABLE new_number_suggestion RENAME TO number_suggestion;
