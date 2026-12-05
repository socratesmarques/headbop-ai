BEGIN;
SET LOCAL search_path TO headbop, pg_catalog;
CREATE TABLE IF NOT EXISTS analytics_visits (
 day TEXT NOT NULL, visitor TEXT NOT NULL, page TEXT NOT NULL CHECK(page IN ('home','studio','terms','privacy','support')),
 source TEXT NOT NULL CHECK(source IN ('direct','google','instagram','tiktok','youtube','facebook','other')),
 device TEXT NOT NULL CHECK(device IN ('mobile','tablet','desktop')),
 views INTEGER NOT NULL DEFAULT 0 CHECK(views>=0), last_seen DOUBLE PRECISION NOT NULL,
 PRIMARY KEY(day,visitor,page)
);
CREATE INDEX IF NOT EXISTS analytics_recent ON analytics_visits(last_seen);
CREATE TABLE IF NOT EXISTS analytics_counts (
 day TEXT NOT NULL, event TEXT NOT NULL CHECK(event IN ('checkout')), count INTEGER NOT NULL CHECK(count>=0),
 PRIMARY KEY(day,event)
);
CREATE TABLE IF NOT EXISTS admin_challenges (
 id TEXT PRIMARY KEY, session_hash TEXT NOT NULL, code_hash TEXT NOT NULL,
 expires_at DOUBLE PRECISION NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1))
);
CREATE INDEX IF NOT EXISTS admin_challenge_expiry ON admin_challenges(expires_at);
CREATE TABLE IF NOT EXISTS admin_sessions (
 session_hash TEXT PRIMARY KEY, expires_at DOUBLE PRECISION NOT NULL
);
ALTER TABLE analytics_visits ENABLE ROW LEVEL SECURITY;
ALTER TABLE analytics_visits FORCE ROW LEVEL SECURITY;
REVOKE ALL ON analytics_visits FROM PUBLIC;
CREATE POLICY server_only ON analytics_visits TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON analytics_visits TO headbop_server;
ALTER TABLE analytics_counts ENABLE ROW LEVEL SECURITY;
ALTER TABLE analytics_counts FORCE ROW LEVEL SECURITY;
REVOKE ALL ON analytics_counts FROM PUBLIC;
CREATE POLICY server_only ON analytics_counts TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON analytics_counts TO headbop_server;
ALTER TABLE admin_challenges ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin_challenges FORCE ROW LEVEL SECURITY;
REVOKE ALL ON admin_challenges FROM PUBLIC;
CREATE POLICY server_only ON admin_challenges TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON admin_challenges TO headbop_server;
ALTER TABLE admin_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE admin_sessions FORCE ROW LEVEL SECURITY;
REVOKE ALL ON admin_sessions FROM PUBLIC;
CREATE POLICY server_only ON admin_sessions TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON admin_sessions TO headbop_server;
DO $$ BEGIN
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='anon') THEN
  REVOKE ALL ON analytics_visits,analytics_counts,admin_challenges,admin_sessions FROM anon;
 END IF;
 IF EXISTS (SELECT FROM pg_roles WHERE rolname='authenticated') THEN
  REVOKE ALL ON analytics_visits,analytics_counts,admin_challenges,admin_sessions FROM authenticated;
 END IF;
END $$;
COMMIT;
