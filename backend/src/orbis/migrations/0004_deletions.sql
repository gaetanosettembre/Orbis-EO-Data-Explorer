-- Opt-in deletion of duplicate copies (see docs/brief.md, data-safety exception).
ALTER TABLE sources ADD COLUMN allow_delete INTEGER NOT NULL DEFAULT 0;

-- Every file Orbis deleted: kept even when the source is later removed.
CREATE TABLE deletions (
    id            INTEGER PRIMARY KEY,
    deleted_at    TEXT NOT NULL,
    source_id     INTEGER REFERENCES sources(id) ON DELETE SET NULL,
    source_name   TEXT NOT NULL,
    product_id    TEXT NOT NULL,
    path          TEXT NOT NULL,
    size          INTEGER NOT NULL,
    method        TEXT NOT NULL,                    -- 'trash' | 'permanent'
    kept_path     TEXT NOT NULL                     -- the copy that was kept
);
