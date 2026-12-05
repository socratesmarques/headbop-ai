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
