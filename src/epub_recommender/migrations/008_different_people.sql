-- Look-alike author names a person said are not the same, so they aren't asked about again (ADR-004).
CREATE TABLE different_people (
    one_key   TEXT NOT NULL,  -- author_key of a name
    other_key TEXT NOT NULL,
    PRIMARY KEY (one_key, other_key),
    CHECK (one_key < other_key)
) STRICT, WITHOUT ROWID;
