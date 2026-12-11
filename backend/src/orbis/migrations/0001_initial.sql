-- Initial schema. Timestamps are ISO-8601 UTC strings; geometry is GeoJSON text (EPSG:4326).

CREATE TABLE sources (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL UNIQUE,
    root_path     TEXT NOT NULL,
    enabled       INTEGER NOT NULL DEFAULT 1,
    watch         INTEGER NOT NULL DEFAULT 0,
    origin        TEXT NOT NULL DEFAULT 'user',     -- 'user' (CLI/UI) or 'config' (config file)
    reachable     INTEGER,                          -- NULL until first check
    last_checked_at TEXT,
    last_scan_at  TEXT,
    created_at    TEXT NOT NULL
);

CREATE TABLE scenes (
    id              INTEGER PRIMARY KEY,
    product_id      TEXT NOT NULL UNIQUE,
    mission         TEXT NOT NULL,
    reader          TEXT NOT NULL,
    platform        TEXT,
    instrument      TEXT,
    product_level   TEXT,
    processing      TEXT,
    datetime_start  TEXT,
    datetime_end    TEXT,
    geometry        TEXT,
    geometry_source TEXT NOT NULL DEFAULT 'none',
    bbox_west       REAL,
    bbox_south      REAL,
    bbox_east       REAL,
    bbox_north      REAL,
    cloud_cover     REAL,
    properties      TEXT NOT NULL DEFAULT '{}',
    quality         INTEGER NOT NULL DEFAULT 0,      -- higher = better metadata; see store.py
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX idx_scenes_mission ON scenes(mission);
CREATE INDEX idx_scenes_level ON scenes(product_level);
CREATE INDEX idx_scenes_start ON scenes(datetime_start);

CREATE TABLE locations (
    id            INTEGER PRIMARY KEY,
    scene_id      INTEGER NOT NULL REFERENCES scenes(id) ON DELETE CASCADE,
    source_id     INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    path          TEXT NOT NULL,
    rel_path      TEXT NOT NULL,
    container     TEXT NOT NULL,                    -- 'he5' | 'zip'
    size          INTEGER NOT NULL,
    mtime         REAL NOT NULL,
    index_status  TEXT NOT NULL,                    -- 'ok' | 'error'
    index_message TEXT,
    missing       INTEGER NOT NULL DEFAULT 0,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    UNIQUE (source_id, rel_path)
);
CREATE INDEX idx_locations_scene ON locations(scene_id);

CREATE TABLE scan_runs (
    id            INTEGER PRIMARY KEY,
    source_id     INTEGER REFERENCES sources(id) ON DELETE CASCADE,
    started_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL,                    -- 'running' | 'done' | 'unreachable' | 'failed'
    files_seen    INTEGER NOT NULL DEFAULT 0,
    candidates    INTEGER NOT NULL DEFAULT 0,
    indexed       INTEGER NOT NULL DEFAULT 0,
    skipped       INTEGER NOT NULL DEFAULT 0,
    missing       INTEGER NOT NULL DEFAULT 0,
    errors        INTEGER NOT NULL DEFAULT 0,
    message       TEXT
);

CREATE TABLE scan_errors (
    id            INTEGER PRIMARY KEY,
    scan_run_id   INTEGER REFERENCES scan_runs(id) ON DELETE CASCADE,
    source_id     INTEGER REFERENCES sources(id) ON DELETE CASCADE,
    path          TEXT NOT NULL,
    kind          TEXT NOT NULL,                    -- 'read' | 'walk' | 'internal'
    message       TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_scan_errors_source ON scan_errors(source_id);
