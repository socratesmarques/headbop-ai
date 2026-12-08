BEGIN;
SET LOCAL search_path TO headbop, pg_catalog;
CREATE TABLE IF NOT EXISTS showcase_videos (
    slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 1 AND 3),
    title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 64),
    revision TEXT NOT NULL CHECK(length(revision)=32),
    video BYTEA NOT NULL CHECK(length(video) BETWEEN 1 AND 6291456),
    poster BYTEA NOT NULL CHECK(length(poster) BETWEEN 1 AND 524288),
    duration DOUBLE PRECISION NOT NULL CHECK(duration BETWEEN 0.5 AND 30),
    updated_at DOUBLE PRECISION NOT NULL
);
ALTER TABLE showcase_videos ENABLE ROW LEVEL SECURITY;
ALTER TABLE showcase_videos FORCE ROW LEVEL SECURITY;
REVOKE ALL ON showcase_videos FROM PUBLIC;
CREATE POLICY server_only ON showcase_videos TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON showcase_videos TO headbop_server;
DO $$ BEGIN
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
  REVOKE ALL ON showcase_videos FROM anon;
 END IF;
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN
  REVOKE ALL ON showcase_videos FROM authenticated;
 END IF;
END $$;
COMMIT;
