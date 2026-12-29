-- Size and time of the files behind a copy. The same stamp means nothing changed, so the file isn't opened again.
ALTER TABLE copy ADD COLUMN file_stamp TEXT;
