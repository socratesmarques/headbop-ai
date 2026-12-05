CREATE TABLE IF NOT EXISTS preview_jobs (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), project_id TEXT NOT NULL,
 network_hash TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('reserved','succeeded','failed')),
 free INTEGER NOT NULL CHECK(free IN (0,1)), created_at REAL NOT NULL, expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS preview_user ON preview_jobs(user_id,state,free);
CREATE INDEX IF NOT EXISTS preview_network ON preview_jobs(network_hash,state,created_at);
CREATE TABLE IF NOT EXISTS orders (
 id TEXT PRIMARY KEY, reference TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
 status TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents>=0),
 currency TEXT NOT NULL CHECK(currency='BRL'), product_id TEXT NOT NULL,
 checked_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_email_reference ON orders(email,reference);
CREATE TABLE IF NOT EXISTS licenses (
 order_id TEXT PRIMARY KEY REFERENCES orders(id), active INTEGER NOT NULL CHECK(active IN (0,1)),
 revoked_at REAL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS license_access (
 user_id TEXT NOT NULL REFERENCES users(id), order_id TEXT NOT NULL REFERENCES licenses(order_id),
 verified_at REAL NOT NULL, PRIMARY KEY(user_id,order_id)
);
CREATE TABLE IF NOT EXISTS webhook_events (
 id TEXT PRIMARY KEY, order_id TEXT NOT NULL, event TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('received','processed','ignored')),
 attempts INTEGER NOT NULL DEFAULT 0, next_attempt REAL NOT NULL,
 created_at REAL NOT NULL, processed_at REAL
);
CREATE INDEX IF NOT EXISTS webhook_pending ON webhook_events(state,next_attempt);
CREATE TABLE IF NOT EXISTS recovery_challenges (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), order_id TEXT REFERENCES orders(id),
 code_hash TEXT NOT NULL, expires_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 consumed INTEGER NOT NULL DEFAULT 0 CHECK(consumed IN (0,1))
);
CREATE INDEX IF NOT EXISTS recovery_expiry ON recovery_challenges(expires_at);
