-- Every rename of a library file (ADR-002). A row is written before its file is touched, so a rename that was interrupted
-- is known. Undoing one is another rename.
CREATE TABLE renamed_file (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    copy_id    INTEGER NOT NULL REFERENCES copy(id) ON DELETE CASCADE,
    old_path   TEXT NOT NULL,  -- inside the library root
    new_path   TEXT NOT NULL,
    done       INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
    renamed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;

-- The reader looked at this new name and wants to keep the old one. Another new name is asked about again.
CREATE TABLE kept_name (
    copy_id INTEGER PRIMARY KEY REFERENCES copy(id) ON DELETE CASCADE,
    name    TEXT NOT NULL
) STRICT;
