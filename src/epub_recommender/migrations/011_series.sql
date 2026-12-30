-- Whose series it is. Two authors can use the same series name, so a name alone doesn't find a series.
CREATE TABLE series_person (
    series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    person_id INTEGER NOT NULL REFERENCES person(id) ON DELETE CASCADE,
    PRIMARY KEY (series_id, person_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX series_person_by_person ON series_person(person_id);

-- Series with similar names that the reader says are not the same.
CREATE TABLE different_series (
    one_id   INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    other_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    PRIMARY KEY (one_id, other_id),
    CHECK (one_id < other_id)
) STRICT, WITHOUT ROWID;

-- The reading order across a universe, from a file name such as "AB01 - ". series_number stays the published number.
ALTER TABLE work ADD COLUMN order_code TEXT;
ALTER TABLE work ADD COLUMN order_number REAL;
