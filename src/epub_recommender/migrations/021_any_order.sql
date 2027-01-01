-- The reader says that the books of this series can be read in any order, such as a publisher's line of separate stories (SER-6).
ALTER TABLE series ADD COLUMN any_order INTEGER NOT NULL DEFAULT 0 CHECK (any_order IN (0, 1));
