-- Details the reader corrected (UI-12). They win over what the files, Libib, a lookup or the AI say, also after a scan.
CREATE TABLE correction (
    work_id     INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    field       TEXT NOT NULL CHECK (field <> ''),          -- 'title', 'authors', 'series', 'number', 'description' or a score
    value       TEXT NOT NULL CHECK (json_valid(value)),
    was         TEXT NOT NULL CHECK (json_valid(was)),      -- before the reader's first change
    base        TEXT NOT NULL CHECK (json_valid(base)),     -- the default: what the files and the other sources say now
    base_source TEXT,
    changed_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (work_id, field)
) STRICT;

-- Two books with one author and title that the reader wants to keep apart.
CREATE TABLE different_book (
    one_id   INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    other_id INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    PRIMARY KEY (one_id, other_id),
    CHECK (one_id < other_id)
) STRICT;

-- "Start with" as it was last written in series.csv, so an older list can't undo a start that was chosen in the app since.
ALTER TABLE series ADD COLUMN listed_start TEXT;
UPDATE series SET listed_start = coalesce((SELECT title FROM work WHERE id = entry_work_id), '');
