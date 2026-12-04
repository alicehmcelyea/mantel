-- Mantel database schema.
-- The database describes the archive; the original files on disk are the archive.
-- Everything here can be rebuilt by re-running the import, except what people
-- type into the app (captions, collections), which the importer never overwrites.

CREATE TABLE IF NOT EXISTS media (
    id              TEXT PRIMARY KEY,          -- stable id, derived from the file's content hash
    sha256          TEXT NOT NULL UNIQUE,      -- content hash, used to spot duplicates and verify backups
    path            TEXT NOT NULL,             -- location relative to originals_dir
    size_bytes      INTEGER,                   -- with mtime, lets re-imports skip unchanged files
    mtime           REAL,
    kind            TEXT NOT NULL,             -- 'photo' or 'video'
    width           INTEGER,
    height          INTEGER,
    taken_at        TEXT,                      -- ISO date/time the photo was taken, if known
    date_precision  TEXT NOT NULL DEFAULT 'exact',  -- 'exact', 'day', 'month', 'year', 'approx', 'unknown'
    date_source     TEXT,                      -- where taken_at came from: 'sidecar', 'exif', 'file', 'manual'
    added_at        TEXT NOT NULL,             -- when it entered the archive
    contributor     TEXT,                      -- who added it (NULL for the original desktop import)
    source          TEXT NOT NULL DEFAULT 'import',  -- 'import' or 'upload'
    title           TEXT,                      -- title from Apple Photos, if any
    caption         TEXT,                      -- caption written by family (never overwritten by import)
    latitude        REAL,
    longitude       REAL,
    photos_uuid     TEXT                       -- Apple Photos id, when known
);

CREATE INDEX IF NOT EXISTS media_taken_at ON media (taken_at);

-- Albums and keywords carried over from Apple Photos (via the export's sidecars).
CREATE TABLE IF NOT EXISTS tag (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS media_tag (
    media_id  TEXT NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    tag_id    INTEGER NOT NULL REFERENCES tag(id) ON DELETE CASCADE,
    PRIMARY KEY (media_id, tag_id)
);

-- People named in Apple Photos (faces).
CREATE TABLE IF NOT EXISTS media_person (
    media_id  TEXT NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    name      TEXT NOT NULL,
    PRIMARY KEY (media_id, name)
);

-- Collections people browse: categories (Holidays...), weddings, children, trips.
-- Filled in milestone 2; defined now so the shape is settled.
CREATE TABLE IF NOT EXISTS collection (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL,      -- 'category', 'wedding', 'child', 'trip'
    slug         TEXT NOT NULL UNIQUE,
    name         TEXT NOT NULL,      -- e.g. 'Holidays', '[Name] & [Name]', 'Ireland'
    starts_on    TEXT,               -- wedding date, birth date, trip start
    ends_on      TEXT,
    place        TEXT,
    description  TEXT,
    cover_id     TEXT REFERENCES media(id) ON DELETE SET NULL,
    sort_order   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS media_collection (
    media_id       TEXT NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    collection_id  INTEGER NOT NULL REFERENCES collection(id) ON DELETE CASCADE,
    role           TEXT,             -- e.g. 'artwork' on a child's page, 'wedding' or 'life' on a couple's
    PRIMARY KEY (media_id, collection_id)
);

-- Rules that turn Apple Photos albums into collections during import,
-- e.g. album 'Mom & Dad Wedding' -> wedding collection.
CREATE TABLE IF NOT EXISTS album_rule (
    tag_name       TEXT PRIMARY KEY,
    collection_id  INTEGER NOT NULL REFERENCES collection(id) ON DELETE CASCADE,
    role           TEXT
);
