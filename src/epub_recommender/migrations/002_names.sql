-- People and series with their other names (ADR-004).

CREATE TABLE person (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (name <> '')  -- preferred name, "Last, First"
) STRICT;

-- Every name a person goes by, the preferred one and pen names included.
CREATE TABLE person_alias (
    key       TEXT PRIMARY KEY CHECK (key <> ''),  -- author_key(name): a name can belong to one person only
    person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
    name      TEXT NOT NULL
) STRICT;
CREATE INDEX person_alias_by_person ON person_alias(person_id);

CREATE TABLE work_author (
    work_id   INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES person(id),
    position  INTEGER NOT NULL DEFAULT 1,  -- 1 is the first author on the cover
    PRIMARY KEY (work_id, person_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX work_author_by_person ON work_author(person_id);

CREATE TABLE series (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL CHECK (name <> ''),
    parent_id     INTEGER REFERENCES series(id) ON DELETE SET NULL,  -- the universe this is part of
    entry_work_id INTEGER REFERENCES work(id) ON DELETE SET NULL     -- where to start, when it isn't the lowest number
) STRICT;

-- Not unique across series: two authors can use the same series name.
CREATE TABLE series_alias (
    series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    key       TEXT NOT NULL CHECK (key <> ''),  -- series_key(name)
    name      TEXT NOT NULL,
    PRIMARY KEY (series_id, key)
) STRICT, WITHOUT ROWID;
CREATE INDEX series_alias_by_key ON series_alias(key);

-- One position per work. A series without a number means the position is unknown (#ZZ), never first.
ALTER TABLE work ADD COLUMN series_id INTEGER REFERENCES series(id);
ALTER TABLE work ADD COLUMN series_source TEXT REFERENCES info_source(name);
ALTER TABLE work ADD COLUMN series_number REAL CHECK (series_number IS NULL OR series_id IS NOT NULL);
ALTER TABLE work ADD COLUMN series_number_source TEXT REFERENCES info_source(name);
CREATE INDEX work_by_series ON work(series_id, series_number);

-- A series inside itself would make every walk up the tree endless.
CREATE TRIGGER series_parent_loop BEFORE UPDATE OF parent_id ON series WHEN NEW.parent_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'A series cannot be inside itself') WHERE NEW.id IN (
        WITH RECURSIVE above(id) AS (
            SELECT NEW.parent_id
            UNION
            SELECT series.parent_id FROM series JOIN above ON series.id = above.id WHERE series.parent_id IS NOT NULL
        )
        SELECT id FROM above);
END;
