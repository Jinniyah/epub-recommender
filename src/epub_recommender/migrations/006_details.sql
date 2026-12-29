-- What the scan reads from inside a book. Covers are kept as files, named by copy ID, in data/covers.
ALTER TABLE copy ADD COLUMN blurb TEXT;         -- already sanitized HTML
ALTER TABLE copy ADD COLUMN blurb_source TEXT REFERENCES info_source(name);
ALTER TABLE copy ADD COLUMN details_stamp TEXT;  -- the file_stamp they were read at
