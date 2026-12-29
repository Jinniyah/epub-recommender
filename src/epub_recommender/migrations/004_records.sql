-- Profiles, searches and feedback, AI costs, match decisions and raw Libib rows.

-- What the AI says about a work (ADR-006). The newest row for a work is the current one.
CREATE TABLE profile (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id        INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    data           TEXT NOT NULL CHECK (json_valid(data)),
    model          TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    confidence     REAL CHECK (confidence BETWEEN 0 AND 1),
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
CREATE INDEX profile_by_work ON profile(work_id, id);

CREATE TABLE search (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    request        TEXT NOT NULL,                                   -- the reader's words
    interpretation TEXT NOT NULL CHECK (json_valid(interpretation)),  -- how they were understood
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;

-- One "doesn't fit" answer about one book in one search (ADR-007). Undone answers stay, but count for nothing.
CREATE TABLE feedback (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id     INTEGER NOT NULL REFERENCES search(id),
    work_id       INTEGER NOT NULL REFERENCES work(id),
    outcome       TEXT NOT NULL CHECK (outcome IN ('not_today', 'read', 'never')),
    typed_reason  TEXT,  -- the reader's exact words, kept even when the AI couldn't be reached
    carry_forward INTEGER NOT NULL DEFAULT 1 CHECK (carry_forward IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    undone_at     TEXT
) STRICT;
CREATE INDEX feedback_by_search ON feedback(search_id);
CREATE INDEX feedback_by_work ON feedback(work_id);

-- What that answer said about the book: "too violent" is trait 'violence', wants 'less', at this book's level.
CREATE TABLE feedback_reason (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    feedback_id INTEGER NOT NULL REFERENCES feedback(id) ON DELETE CASCADE,
    trait       TEXT NOT NULL CHECK (trait <> ''),
    wants       TEXT NOT NULL CHECK (wants IN ('less', 'more')),
    level       INTEGER CHECK (level BETWEEN 0 AND 3),  -- NULL for traits without a scale, such as the author
    given       TEXT NOT NULL CHECK (given IN ('tapped', 'typed')),
    removed_at  TEXT,  -- the reader removed it from what was learned
    UNIQUE (feedback_id, trait, wants)
) STRICT;

-- What was shown and done, for measuring picks later (ADR-005).
CREATE TABLE event_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    kind            TEXT NOT NULL CHECK (kind <> ''),  -- 'shown', 'read_it', 'undo', ...
    search_id       INTEGER REFERENCES search(id),
    work_id         INTEGER REFERENCES work(id) ON DELETE SET NULL,
    position        INTEGER,  -- place in the results, from 1
    scoring_version TEXT,
    replaces_id     INTEGER REFERENCES event_log(id),  -- the 'shown' event of the pick this one took over from
    detail          TEXT CHECK (detail IS NULL OR json_valid(detail)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (kind <> 'shown' OR (search_id IS NOT NULL AND position IS NOT NULL AND scoring_version IS NOT NULL))
) STRICT;
CREATE INDEX event_log_by_search ON event_log(search_id);

-- Every AI call, usable answer or not.
CREATE TABLE cost_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    purpose    TEXT NOT NULL,  -- 'profile', 'parse', 'rerank', 'reason'
    provider   TEXT NOT NULL,
    model      TEXT NOT NULL,
    tokens_in  INTEGER NOT NULL CHECK (tokens_in >= 0),
    tokens_out INTEGER NOT NULL CHECK (tokens_out >= 0),
    cost_usd   REAL NOT NULL CHECK (cost_usd >= 0),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
CREATE INDEX cost_log_by_date ON cost_log(created_at);

-- The reader's answers about near matches. Kept by matching key, not ID, so they survive a re-scan.
CREATE TABLE match_decision (
    author_key  TEXT NOT NULL,
    one_title   TEXT NOT NULL,
    other_title TEXT NOT NULL,
    same_book   INTEGER NOT NULL CHECK (same_book IN (0, 1)),
    decided_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (author_key, one_title, other_title),
    CHECK (one_title < other_title)  -- one way round only, so a pair can't have two answers
) STRICT, WITHOUT ROWID;

-- Each Libib row as exported, for series hints, "Found in:" notes and the first reading history.
CREATE TABLE libib_row (
    libib_id    TEXT PRIMARY KEY,
    data        TEXT NOT NULL CHECK (json_valid(data)),
    work_id     INTEGER REFERENCES work(id) ON DELETE SET NULL,
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
) STRICT;
CREATE INDEX libib_row_by_work ON libib_row(work_id);
