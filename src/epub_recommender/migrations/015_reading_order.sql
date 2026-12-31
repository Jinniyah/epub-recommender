-- The reader's own order of a list of books, such as the ones being read. A book without a place is new and comes first.
CREATE TABLE list_item (
    list    TEXT NOT NULL CHECK (list <> ''),  -- 'reading'
    work_id INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    place   INTEGER NOT NULL CHECK (place > 0),
    PRIMARY KEY (list, work_id)
) STRICT;
