-- What an outside source says about a book's place in its series (ADR-011). Used only after the reader says yes.
-- A row without a number means the source was asked and had none, so it isn't asked again.
CREATE TABLE number_suggestion (
    work_id      INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    service      TEXT NOT NULL CHECK (service <> ''),  -- 'ISFDB' or 'Wikidata'
    series_name  TEXT,  -- as the source has it: it can be the universe instead of the series
    number       REAL,
    accepted     INTEGER CHECK (accepted IN (0, 1)),  -- NULL: not answered yet
    looked_up_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (work_id, service),
    CHECK (accepted IS NULL OR number IS NOT NULL)
) STRICT, WITHOUT ROWID;
