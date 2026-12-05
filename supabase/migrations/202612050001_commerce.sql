-- Apply as database owner. Set runtime password separately, never in this migration.
BEGIN;
CREATE SCHEMA IF NOT EXISTS headbop;
REVOKE ALL ON SCHEMA headbop FROM PUBLIC;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='headbop_server') THEN
  CREATE ROLE headbop_server LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
 END IF;
END $$;
SET LOCAL search_path TO headbop, pg_catalog;

                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0, 1)),
                    auth_version INTEGER NOT NULL DEFAULT 1,
                    created_at DOUBLE PRECISION NOT NULL,
                    password_changed_at DOUBLE PRECISION NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    auth_version INTEGER NOT NULL,
                    csrf TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL,
                    expires_at DOUBLE PRECISION NOT NULL
                );
                CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
                CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
                CREATE TABLE IF NOT EXISTS guest_owners (
                    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    scope_hash TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL
                );
                CREATE INDEX IF NOT EXISTS guest_scope ON guest_owners(scope_hash);
                CREATE TABLE IF NOT EXISTS rate_limits (
                    bucket TEXT PRIMARY KEY,
                    count INTEGER NOT NULL,
                    expires_at DOUBLE PRECISION NOT NULL
                );
                CREATE INDEX IF NOT EXISTS rate_limit_expiry ON rate_limits(expires_at);
            CREATE TABLE IF NOT EXISTS preview_jobs (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), project_id TEXT NOT NULL,
 network_hash TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','succeeded','failed')),
 free INTEGER NOT NULL CHECK(free IN (0,1)), created_at DOUBLE PRECISION NOT NULL, expires_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS preview_user ON preview_jobs(user_id,state,free);
CREATE INDEX IF NOT EXISTS preview_network ON preview_jobs(network_hash,state,created_at);
CREATE TABLE IF NOT EXISTS orders (
 id TEXT PRIMARY KEY, reference TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
 status TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents>=0),
 currency TEXT NOT NULL CHECK(currency='BRL'), product_id TEXT NOT NULL,
 checked_at DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_email_reference ON orders(email,reference);
CREATE TABLE IF NOT EXISTS licenses (
 order_id TEXT PRIMARY KEY REFERENCES orders(id), active INTEGER NOT NULL CHECK(active IN (0,1)),
 revoked_at DOUBLE PRECISION, updated_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS license_access (
 user_id TEXT NOT NULL REFERENCES users(id), order_id TEXT NOT NULL REFERENCES licenses(order_id),
 verified_at DOUBLE PRECISION NOT NULL, PRIMARY KEY(user_id,order_id)
);
CREATE TABLE IF NOT EXISTS webhook_events (
 id TEXT PRIMARY KEY, order_id TEXT NOT NULL, event TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('received','processed','ignored')),
 attempts INTEGER NOT NULL DEFAULT 0, next_attempt DOUBLE PRECISION NOT NULL,
 created_at DOUBLE PRECISION NOT NULL, processed_at DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS webhook_pending ON webhook_events(state,next_attempt);
CREATE TABLE IF NOT EXISTS recovery_challenges (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), order_id TEXT REFERENCES orders(id),
 code_hash TEXT NOT NULL, expires_at DOUBLE PRECISION NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1))
);
CREATE INDEX IF NOT EXISTS recovery_expiry ON recovery_challenges(expires_at);

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;
REVOKE ALL ON users FROM PUBLIC;
CREATE POLICY server_only ON users TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON users TO headbop_server;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions FORCE ROW LEVEL SECURITY;
REVOKE ALL ON sessions FROM PUBLIC;
CREATE POLICY server_only ON sessions TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON sessions TO headbop_server;
ALTER TABLE guest_owners ENABLE ROW LEVEL SECURITY;
ALTER TABLE guest_owners FORCE ROW LEVEL SECURITY;
REVOKE ALL ON guest_owners FROM PUBLIC;
CREATE POLICY server_only ON guest_owners TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON guest_owners TO headbop_server;
ALTER TABLE rate_limits ENABLE ROW LEVEL SECURITY;
ALTER TABLE rate_limits FORCE ROW LEVEL SECURITY;
REVOKE ALL ON rate_limits FROM PUBLIC;
CREATE POLICY server_only ON rate_limits TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON rate_limits TO headbop_server;
ALTER TABLE preview_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE preview_jobs FORCE ROW LEVEL SECURITY;
REVOKE ALL ON preview_jobs FROM PUBLIC;
CREATE POLICY server_only ON preview_jobs TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON preview_jobs TO headbop_server;
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE orders FORCE ROW LEVEL SECURITY;
REVOKE ALL ON orders FROM PUBLIC;
CREATE POLICY server_only ON orders TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON orders TO headbop_server;
ALTER TABLE licenses ENABLE ROW LEVEL SECURITY;
ALTER TABLE licenses FORCE ROW LEVEL SECURITY;
REVOKE ALL ON licenses FROM PUBLIC;
CREATE POLICY server_only ON licenses TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON licenses TO headbop_server;
ALTER TABLE license_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE license_access FORCE ROW LEVEL SECURITY;
REVOKE ALL ON license_access FROM PUBLIC;
CREATE POLICY server_only ON license_access TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON license_access TO headbop_server;
ALTER TABLE webhook_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE webhook_events FORCE ROW LEVEL SECURITY;
REVOKE ALL ON webhook_events FROM PUBLIC;
CREATE POLICY server_only ON webhook_events TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON webhook_events TO headbop_server;
ALTER TABLE recovery_challenges ENABLE ROW LEVEL SECURITY;
ALTER TABLE recovery_challenges FORCE ROW LEVEL SECURITY;
REVOKE ALL ON recovery_challenges FROM PUBLIC;
CREATE POLICY server_only ON recovery_challenges TO headbop_server USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON recovery_challenges TO headbop_server;
GRANT USAGE ON SCHEMA headbop TO headbop_server;
-- Do not add headbop to Supabase's exposed API schemas. No anon/authenticated grants.
ALTER DEFAULT PRIVILEGES IN SCHEMA headbop REVOKE ALL ON TABLES FROM PUBLIC;
COMMIT;
