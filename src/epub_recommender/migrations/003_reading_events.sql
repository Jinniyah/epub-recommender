-- Reading history as events (ADR-005). Status is worked out from these rows and never stored.
CREATE TABLE reading_event (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id    INTEGER NOT NULL REFERENCES work(id),  -- a work with history can't be deleted
    kind       TEXT NOT NULL CHECK (kind IN ('started', 'finished', 'didnt_finish')),
    date       TEXT CHECK (date IS NULL OR CASE length(date)  -- '2019', '2019-05', '2019-05-20', or NULL: unknown
                    WHEN 4 THEN strftime('%Y-%m-%d', date || '-01-01') IS date || '-01-01'
                    WHEN 7 THEN strftime('%Y-%m-%d', date || '-01') IS date || '-01'
                    WHEN 10 THEN strftime('%Y-%m-%d', date) IS date
                    ELSE 0 END),
    rating     REAL CHECK (rating BETWEEN 0.5 AND 5 AND rating * 2 = CAST(rating * 2 AS INTEGER)),  -- half stars
    reason     TEXT,  -- why it wasn't finished
    source     TEXT NOT NULL REFERENCES info_source(name),
    batch_id   TEXT,  -- the same for events recorded in one bulk action, so one undo removes them all
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (kind <> 'started' OR (rating IS NULL AND reason IS NULL))
) STRICT;
CREATE INDEX reading_event_by_work ON reading_event(work_id);
CREATE INDEX reading_event_by_batch ON reading_event(batch_id);
