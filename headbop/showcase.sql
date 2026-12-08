CREATE TABLE IF NOT EXISTS showcase_videos (
    slot INTEGER PRIMARY KEY CHECK(slot BETWEEN 1 AND 3),
    title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 64),
    revision TEXT NOT NULL CHECK(length(revision)=32),
    video BYTEA NOT NULL CHECK(length(video) BETWEEN 1 AND 6291456),
    poster BYTEA NOT NULL CHECK(length(poster) BETWEEN 1 AND 524288),
    duration DOUBLE PRECISION NOT NULL CHECK(duration BETWEEN 0.5 AND 30),
    updated_at DOUBLE PRECISION NOT NULL
);
