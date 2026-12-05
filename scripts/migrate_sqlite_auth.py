"""Offline, one-time auth migration preserving immutable project owner IDs.

Stop ALL writers; back up SQLite and the media directory first. The destination
must contain no identities. SUPABASE_DB_URL is read only from the environment.
This intentionally does not migrate media or reset a commercial allowance.
"""

import argparse
import os
from pathlib import Path
import sqlite3

from headbop.database import SupabaseAuthStore

TABLES = {
    "users": "id,username,password_hash,disabled,auth_version,created_at,password_changed_at",
    "sessions": "token_hash,user_id,auth_version,csrf,created_at,expires_at",
    "guest_owners": "user_id,scope_hash,created_at",
    "rate_limits": "bucket,count,expires_at",
}


def migrate(source, target):
    with sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True) as old:
        if old.execute("SELECT 1 FROM sqlite_master WHERE name='preview_jobs'").fetchone():
            raise ValueError(
                "Commercial SQLite needs an explicit complete migration; refusing to reset usage"
            )
        with target._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                    raise ValueError("Destination must be empty")
                counts = {}
                for table, columns in TABLES.items():
                    rows = old.execute(f"SELECT {columns} FROM {table}").fetchall()
                    placeholders = ",".join("?" for _ in columns.split(","))
                    for row in rows:
                        db.execute(f"INSERT INTO {table}({columns}) VALUES({placeholders})", row)
                    counts[table] = len(rows)
                db.commit()
                return counts
            except Exception:
                db.rollback()
                raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    target = SupabaseAuthStore(os.environ["SUPABASE_DB_URL"])
    try:
        target.open()
        print(migrate(args.source, target))
    finally:
        target.pool.close()
