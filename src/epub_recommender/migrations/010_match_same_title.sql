-- A decision can now also be about one title: copies of it with different series numbers. Then both titles are the same.
CREATE TABLE match_decision_new (
    author_key  TEXT NOT NULL,  -- any name of the author: look it up through the aliases
    one_title   TEXT NOT NULL,
    other_title TEXT NOT NULL,
    same_book   INTEGER NOT NULL CHECK (same_book IN (0, 1)),
    decided_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (author_key, one_title, other_title),
    CHECK (one_title <= other_title)  -- one way round only, so a pair can't have two answers
) STRICT, WITHOUT ROWID;
INSERT INTO match_decision_new SELECT * FROM match_decision;
DROP TABLE match_decision;
ALTER TABLE match_decision_new RENAME TO match_decision;
