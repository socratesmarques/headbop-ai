from types import SimpleNamespace
import os

from fastapi import HTTPException
import pytest

from headbop.database import SupabaseAuthStore
from headbop.security import SecurityConfig


def test_trusted_chain_walks_from_right_and_ignores_spoofed_leftmost():
    config = SecurityConfig("production", "https://example.com", 300, 64, ("10.2.0.0/24",))
    config.validate()
    request = SimpleNamespace(
        client=SimpleNamespace(host="10.2.0.10"),
        headers={"x-forwarded-for": "1.1.1.1, 203.0.113.8, 10.2.0.9"},
    )
    assert config.client_peer(request) == "203.0.113.8"
    request.client.host = "198.51.100.5"
    assert config.client_peer(request) == "198.51.100.5"
    request.client.host = "10.2.0.10"
    request.headers = {"x-forwarded-for": "garbage"}
    with pytest.raises(HTTPException):
        config.client_peer(request)


def test_wildcard_proxy_trust_is_rejected():
    with pytest.raises(ValueError):
        SecurityConfig("production", "https://example.com", 300, 64, ("0.0.0.0/0",)).validate()


def test_postgres_runtime_cannot_bypass_rls_or_create_schema():
    if not os.getenv("HEADBOP_TEST_DB_URL"):
        pytest.skip("Requires disposable Postgres")
    import psycopg

    auth = SupabaseAuthStore(os.environ["HEADBOP_TEST_DB_URL"])
    auth.open()
    try:
        with auth._connect() as db:
            rows = db.execute("""SELECT c.relrowsecurity,c.relforcerowsecurity FROM pg_class c
                              JOIN pg_namespace n ON n.oid=c.relnamespace
                              WHERE n.nspname='headbop' AND c.relkind='r'""").fetchall()
            assert len(rows) == 14  # Ten commercial tables plus four analytics/admin tables.
            assert all(row["relrowsecurity"] and row["relforcerowsecurity"] for row in rows)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute("CREATE TABLE headbop.forbidden(id text)")
            assert (
                db.execute(
                    "SELECT has_schema_privilege('public','headbop','USAGE') AS allowed"
                ).fetchone()["allowed"]
                is False
            )
    finally:
        auth.pool.close()
