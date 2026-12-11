-- Zips whose file name no reader recognises are identified from their member list; the
-- outcome is remembered per file so unrelated archives are not reopened on every scan.
CREATE TABLE zip_sniffs (
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    rel_path  TEXT NOT NULL,
    size      INTEGER NOT NULL,
    mtime     REAL NOT NULL,
    reader    TEXT,            -- NULL: no reader recognised the archive
    PRIMARY KEY (source_id, rel_path)
);
