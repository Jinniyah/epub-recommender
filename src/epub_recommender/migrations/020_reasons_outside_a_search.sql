-- A reason can also be given after "Life is too short" outside a search (TRK-5). Only search_id changes: it can be empty now.
-- Both tables are made again, because dropping the old feedback would take the reasons that belong to it along.
CREATE TABLE new_feedback (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id     INTEGER REFERENCES search(id),  -- NULL: it wasn't said in a search
    work_id       INTEGER NOT NULL REFERENCES work(id),
    outcome       TEXT NOT NULL CHECK (outcome IN ('not_today', 'read', 'never')),
    typed_reason  TEXT,  -- the reader's exact words, kept even when the AI couldn't be reached
    carry_forward INTEGER NOT NULL DEFAULT 1 CHECK (carry_forward IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    undone_at     TEXT,
    CHECK (search_id IS NOT NULL OR outcome = 'never')
) STRICT;
INSERT INTO new_feedback (id, search_id, work_id, outcome, typed_reason, carry_forward, created_at, undone_at)
    SELECT id, search_id, work_id, outcome, typed_reason, carry_forward, created_at, undone_at FROM feedback;

CREATE TABLE new_feedback_reason (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    feedback_id INTEGER NOT NULL REFERENCES new_feedback(id) ON DELETE CASCADE,  -- renamed below, here too
    trait       TEXT NOT NULL CHECK (trait <> ''),
    wants       TEXT NOT NULL CHECK (wants IN ('less', 'more')),
    level       INTEGER CHECK (level BETWEEN 0 AND 3),  -- NULL for traits without a scale, such as the author
    given       TEXT NOT NULL CHECK (given IN ('tapped', 'typed')),
    removed_at  TEXT,  -- the reader removed it from what was learned
    UNIQUE (feedback_id, trait, wants)
) STRICT;
INSERT INTO new_feedback_reason (id, feedback_id, trait, wants, level, given, removed_at)
    SELECT id, feedback_id, trait, wants, level, given, removed_at FROM feedback_reason;

DROP TABLE feedback_reason;
DROP TABLE feedback;
ALTER TABLE new_feedback RENAME TO feedback;
ALTER TABLE new_feedback_reason RENAME TO feedback_reason;
CREATE INDEX feedback_by_search ON feedback(search_id);
CREATE INDEX feedback_by_work ON feedback(work_id);
