-- The books inside an omnibus file, worked out from its series range on every scan.
CREATE TABLE omnibus_work (
    copy_id INTEGER NOT NULL REFERENCES copy(id) ON DELETE CASCADE,
    work_id INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    PRIMARY KEY (copy_id, work_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX omnibus_work_by_work ON omnibus_work(work_id);

-- The status in a Libib row becomes reading history once. After that the app's own history counts (FR91).
ALTER TABLE libib_row ADD COLUMN history_taken INTEGER NOT NULL DEFAULT 0 CHECK (history_taken IN (0, 1));
