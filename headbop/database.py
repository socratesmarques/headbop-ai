"""Private Supabase Postgres persistence, sharing the audited auth contract.

Only application-owned SQL passes through this adapter. A short advisory lock
serializes mutations across processes; no network work occurs in transactions.
The runtime role cannot create tables, change policies or access public schemas.
"""
from contextlib import contextmanager
import os
import sqlite3
import time

from .auth import AuthStore


class PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, parameters=()):
        import psycopg
        try:
            if query == "BEGIN IMMEDIATE":
                self.connection.execute("BEGIN")
                return self.connection.execute("SELECT pg_advisory_xact_lock(729184210)")
            return self.connection.execute(query.replace("?", "%s"), parameters)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError("Database constraint violated") from exc

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()


class SupabaseAuthStore(AuthStore):
    def __init__(self, dsn):
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        self.clock = time.time
        self.session_ttl_seconds = 7 * 86400
        self.pool = ConnectionPool(dsn, min_size=0, max_size=8, timeout=5,
                                   kwargs={"autocommit": True, "row_factory": dict_row,
                                           "connect_timeout": 5, "prepare_threshold": None},
                                   open=False)

    def open(self):
        self.pool.open()
        with self._connect() as db:
            role = db.execute("SELECT current_user AS name, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
            if role["name"] != "headbop_server" or role["rolsuper"] or role["rolbypassrls"]:
                raise ValueError("Use the restricted headbop_server database role")
            db.execute("SELECT id FROM users LIMIT 1")

    @contextmanager
    def _connect(self):
        with self.pool.connection() as connection:
            connection.execute("SET search_path TO headbop, pg_catalog")
            connection.execute("SET statement_timeout TO '5s'")
            try:
                yield PostgresConnection(connection)
            finally:
                # Roll back any unfinished mutation before returning to the pool.
                connection.rollback()

    def cleanup(self, protected_user_ids=()):
        # Durable identities and usage must never expire with local media.
        with self._connect() as db:
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (self.clock(),))
            db.execute("DELETE FROM rate_limits WHERE expires_at<=?", (self.clock(),))


def auth_store(path):
    dsn = os.getenv("SUPABASE_DB_URL", "")
    return SupabaseAuthStore(dsn) if dsn else AuthStore(path)
