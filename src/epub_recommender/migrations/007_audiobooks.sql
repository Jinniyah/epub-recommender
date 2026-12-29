-- Audiobook details, read from the files.
ALTER TABLE copy ADD COLUMN chapters INTEGER;  -- one audio file each
ALTER TABLE copy ADD COLUMN minutes INTEGER;   -- within about 3%
