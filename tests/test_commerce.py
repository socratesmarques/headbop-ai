"""Commercial authorization is exercised through real DB transactions and HTTP."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import hmac
import json
import os
import time
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from headbop.auth import AuthStore
from headbop.commerce import Commerce, CommerceConfig
from headbop.database import SupabaseAuthStore
from headbop.main import create_app

SECRET = "test-webhook-secret-not-for-production-123456"


@pytest.fixture(params=["sqlite", "postgres"])
def service(request, tmp_path, monkeypatch):
    monkeypatch.setenv("HEADBOP_PRIVACY_KEY", "tests-only-privacy-key-32-characters-long")
    if request.param == "postgres":
        if not os.getenv("HEADBOP_TEST_DB_URL"):
            pytest.skip("Set HEADBOP_TEST_DB_URL to a migrated isolated Postgres database")
        auth = SupabaseAuthStore(os.environ["HEADBOP_TEST_DB_URL"])
        auth.open()
        with auth._connect() as db:
            for table in (
                "recovery_challenges",
                "license_access",
                "licenses",
                "orders",
                "webhook_events",
                "preview_jobs",
                "sessions",
                "guest_owners",
                "rate_limits",
                "users",
            ):
                db.execute(f"DELETE FROM {table}")
    else:
        auth = AuthStore(tmp_path / "auth.sqlite3")
    commerce = Commerce(
        auth, CommerceConfig(True, True, "https://pay.cakto.com.br/test", "product-test", SECRET)
    )
    yield commerce
    commerce.cakto.client.close()
    if request.param == "postgres":
        auth.pool.close()


def guest(service, peer=None):
    return service.auth.create_guest(peer or str(uuid4()))["user"]["id"]


def payload(event="purchase_approved", order_id=None):
    return {
        "event": event,
        "secret": SECRET,
        "data": {
            "id": order_id or str(uuid4()),
            "refId": uuid4().hex[:12],
            "status": "paid",
            "amount": "15.99",
            "baseAmount": "15.00",
            "discount": "0.00",
            "currency": "BRL",
            "product": {"id": "product-test", "type": "unique"},
            "customer": {"email": "buyer@example.com"},
            "subscription": None,
        },
    }


def receive(service, event):
    raw = json.dumps(event).encode()
    timestamp = str(int(service.clock()))
    signature = (
        "v1="
        + hmac.new(SECRET.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    )
    service.receive(raw, timestamp, signature)


def approve(service, monkeypatch, event=None):
    event = event or payload()
    receive(service, event)
    monkeypatch.setattr(service.cakto, "order", lambda order_id: deepcopy(event["data"]))
    service.process_pending()
    return event


def verify(service, user, event):
    challenge, delivery = service.challenge(user, "buyer@example.com", event["data"]["refId"])
    assert delivery is not None
    service.verify(user, challenge, delivery[1])
    return challenge, delivery[1]


def test_two_successes_failures_and_backend_limit(service):
    user = guest(service)
    failed, free = service.reserve(user, "project", "network", 60)
    assert free
    service.finish(failed, False)
    assert service.access(user)["remaining"] == 2
    for remaining in [1, 0]:
        job, free = service.reserve(user, "project", "network", 60)
        service.finish(job, True)
        assert service.access(user)["remaining"] == remaining
    with pytest.raises(HTTPException) as blocked:
        service.reserve(user, "different-project", "different-network", 60)
    assert blocked.value.status_code == 402
    with pytest.raises(HTTPException):
        service.require_premium(user)


def test_reservations_are_atomic(service):
    user = guest(service)

    def attempt(_):
        try:
            return service.reserve(user, uuid4().hex, "shared", 60)[0]
        except HTTPException:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        accepted = [job for job in pool.map(attempt, range(6)) if job]
    assert len(accepted) == 2
    for job in accepted:
        service.finish(job, False)
    assert service.access(user)["remaining"] == 2


def test_cookie_reset_budget_and_network_privacy(service):
    for _ in range(6):
        job, _ = service.reserve(guest(service), "project", "203.0.113.1", 60)
        service.finish(job, True)
    with pytest.raises(HTTPException) as blocked:
        service.reserve(guest(service), "project", "203.0.113.1", 60)
    assert blocked.value.status_code == 429
    with service.auth._connect() as db:
        rows = db.execute("SELECT network_hash FROM preview_jobs").fetchall()
    assert all("203.0.113.1" not in row["network_hash"] for row in rows)


def test_interrupted_reservation_expires_without_charge(service, monkeypatch):
    user = guest(service)
    job, _ = service.reserve(user, "project", "network", 10)
    now = service.clock()
    monkeypatch.setattr(service, "clock", lambda: now + 11)
    service.cleanup()
    assert service.access(user)["remaining"] == 2
    with pytest.raises(RuntimeError):
        service.finish(job, True)


def test_approval_idempotence_recovery_and_revocation(service, monkeypatch):
    user = guest(service)
    event = approve(service, monkeypatch)
    assert not service.access(user)["premium"]  # email/order alone is not authentication
    challenge, code = verify(service, user, event)
    assert service.access(user)["premium"]
    with pytest.raises(HTTPException):
        service.verify(user, challenge, code)  # one use
    for _ in range(3):
        job, free = service.reserve(user, "project", "network", 60)
        assert not free
        service.finish(job, True)
    receive(service, event)
    service.process_pending()
    with service.auth._connect() as db:
        assert db.execute("SELECT count(*) AS n FROM licenses").fetchone()["n"] == 1
        assert db.execute("SELECT count(*) AS n FROM webhook_events").fetchone()["n"] == 1
    refund = deepcopy(event)
    refund["event"] = "refund"
    receive(service, refund)
    assert not service.access(user)["premium"]  # immediate signed-event suspension
    service.process_pending()  # Even a stale API paid response cannot reactivate.
    receive(service, event)
    service.process_pending()
    assert not service.access(user)["premium"]


@pytest.mark.parametrize(
    "status",
    [
        "waiting_payment",
        "refused",
        "chargedback",
        "MED",
        "refunded",
        "authorized",
        "refund_requested",
    ],
)
def test_non_paid_orders_never_grant(service, monkeypatch, status):
    event = payload()
    event["data"]["status"] = status
    approve(service, monkeypatch, event)
    challenge, delivery = service.challenge(
        guest(service), "buyer@example.com", event["data"]["refId"]
    )
    assert delivery is None


@pytest.mark.parametrize("change", ["price", "product", "currency", "subscription"])
def test_wrong_product_amount_currency_or_subscription(service, monkeypatch, change):
    event = payload()
    if change == "price":
        event["data"]["amount"] = "0.15"
    if change == "product":
        event["data"]["product"]["id"] = "other"
    if change == "currency":
        event["data"]["currency"] = "USD"
    if change == "subscription":
        event["data"]["subscription"] = {"id": "subscription"}
    approve(service, monkeypatch, event)
    with service.auth._connect() as db:
        assert db.execute("SELECT count(*) AS n FROM licenses").fetchone()["n"] == 0


def test_signature_tampering_replay_and_missing_headers(service):
    for timestamp, signature in [
        ("", ""),
        (str(int(time.time())), "v1=fake"),
        ("1", "v1=old"),
        ("nan", "v1=bad"),
    ]:
        with pytest.raises(HTTPException) as error:
            service.receive(json.dumps(payload()).encode(), timestamp, signature)
        assert error.value.status_code == 401


def test_v2_inbox_and_provider_outage_retry(service, monkeypatch):
    events = [payload(), payload()]
    receive(service, {"event": "purchase_approved", "data": [e["data"] for e in events]})

    def offline(_):
        raise TimeoutError()

    monkeypatch.setattr(service.cakto, "order", offline)
    service.process_pending()
    with service.auth._connect() as db:
        rows = db.execute("SELECT state,attempts FROM webhook_events").fetchall()
        assert len(rows) == 2 and all(
            row["state"] == "received" and row["attempts"] == 1 for row in rows
        )


def test_recovery_owner_attempt_limit_expiry_and_revocation(service, monkeypatch):
    event = approve(service, monkeypatch)
    user, attacker = guest(service), guest(service)
    challenge, delivery = service.challenge(user, "buyer@example.com", event["data"]["refId"])
    with pytest.raises(HTTPException):
        service.verify(attacker, challenge, delivery[1])
    for _ in range(5):
        with pytest.raises(HTTPException):
            service.verify(user, challenge, "not-the-code")
    with pytest.raises(HTTPException):
        service.verify(user, challenge, delivery[1])
    challenge, delivery = service.challenge(user, "buyer@example.com", event["data"]["refId"])
    now = service.clock()
    monkeypatch.setattr(service, "clock", lambda: now + 601)
    with pytest.raises(HTTPException):
        service.verify(user, challenge, delivery[1])


def test_persistence_across_instances(service, monkeypatch):
    event = approve(service, monkeypatch)
    session = service.auth.create_guest(str(uuid4()))
    user = session["user"]["id"]
    job, _ = service.reserve(user, "project", "network", 60)
    service.finish(job, True)
    verify(service, user, event)
    if isinstance(service.auth, SupabaseAuthStore):
        other_auth = SupabaseAuthStore(os.environ["HEADBOP_TEST_DB_URL"])
        other_auth.open()
    else:
        other_auth = AuthStore(service.auth.path)
    other = Commerce(other_auth, service.config)
    assert other.auth.get_session(session["token"])["user"]["id"] == user
    assert other.access(user)["premium"]
    with other.auth._connect() as db:
        assert (
            db.execute(
                "SELECT count(*) AS n FROM preview_jobs WHERE user_id=? AND state='succeeded'",
                (user,),
            ).fetchone()["n"]
            == 1
        )
    other.cakto.client.close()
    if isinstance(other_auth, SupabaseAuthStore):
        other_auth.pool.close()


def test_http_paywall_protects_all_full_output_variants(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADBOP_ENV", "development")
    monkeypatch.setenv("HEADBOP_COMMERCE", "1")
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("HEADBOP_PUBLIC_ORIGIN", raising=False)
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["Origin"] = "http://testserver"
        session = client.post("/api/auth/guest").json()
        client.headers["X-CSRF-Token"] = session["csrf"]
        pid, path = app.state.store.create(session["user"]["id"])
        for suffix in ["/video", "/video?download=false", "/video?download=true", "/export"]:
            assert client.get(f"/api/projects/{pid}{suffix}").status_code == 402
        assert client.post(f"/api/projects/{pid}/render?full=true").status_code != 202
        assert client.post("/api/access/verify", json={"premium": True}).status_code == 422
        assert client.post("/api/checkout", json={}).status_code == 503
        assert client.post("/api/webhooks/cakto", json=payload()).status_code == 503
        app.state.store.building.discard(pid)


def test_production_requires_persistent_database(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADBOP_ENV", "production")
    monkeypatch.setenv("HEADBOP_PUBLIC_ORIGIN", "https://headbop.example")
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    with pytest.raises(ValueError, match="SUPABASE_DB_URL"):
        with TestClient(create_app(tmp_path)):
            pass


def test_failed_worker_compensates_uncertain_commit(service):
    user = guest(service)
    job, _ = service.reserve(user, "project", "network", 60)
    service.finish(job, True)
    assert service.access(user)["remaining"] == 1
    service.finish(job, False)
    service.finish(job, False)
    assert service.access(user)["remaining"] == 2
    with pytest.raises(HTTPException):
        service.require_completed(job)


def test_offline_auth_migration_preserves_sessions_and_refuses_nonempty(service, tmp_path):
    if not isinstance(service.auth, SupabaseAuthStore):
        pytest.skip("Migration target is Postgres")
    from pathlib import Path
    from runpy import run_path
    migrate = run_path(str(Path(__file__).resolve().parents[1] / "scripts/migrate_sqlite_auth.py"))["migrate"]
    source = AuthStore(tmp_path / "old.sqlite3")
    session = source.create_guest("migration-test")
    counts = migrate(source.path, service.auth)
    assert counts["users"] == 1 and counts["sessions"] == 1
    assert service.auth.get_session(session["token"])["user"]["id"] == session["user"]["id"]
    with pytest.raises(ValueError, match="Destination must be empty"):
        migrate(source.path, service.auth)


@pytest.mark.parametrize("field,value", [
    ("amount", "15.00"), ("amount", "16.98"), ("amount", "15.989"),
    ("amount", "NaN"), ("amount", "Infinity"),
    ("baseAmount", "14.01"), ("baseAmount", "15.99"),
    ("discount", "0.99"), ("discount", "-0.99"),
])
def test_checkout_price_mismatch_never_grants(service, monkeypatch, field, value):
    event = payload()
    event["data"][field] = value
    approve(service, monkeypatch, event)
    with service.auth._connect() as db:
        assert db.execute("SELECT count(*) AS n FROM licenses").fetchone()["n"] == 0


def test_checkout_total_is_persisted_and_recoverable(service, monkeypatch):
    event = approve(service, monkeypatch)
    with service.auth._connect() as db:
        row = db.execute("SELECT amount_cents,currency FROM orders WHERE id=?",
                         (event["data"]["id"],)).fetchone()
        assert row["amount_cents"] == 1599 and row["currency"] == "BRL"
    user = guest(service)
    verify(service, user, event)
    assert service.access(user)["premium"]


@pytest.mark.parametrize('paid_settings', [{'fps': 60}, {'resolution': 1080}])
def test_http_premium_quality_cannot_be_set_or_rendered_by_guest(tmp_path, monkeypatch, paid_settings):
    from headbop.settings import Settings
    monkeypatch.setenv('HEADBOP_ENV', 'development')
    monkeypatch.setenv('HEADBOP_COMMERCE', '1')
    monkeypatch.delenv('SUPABASE_DB_URL', raising=False)
    monkeypatch.delenv('HEADBOP_PUBLIC_ORIGIN', raising=False)
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers['Origin'] = 'http://testserver'
        session = client.post('/api/auth/guest').json()
        client.headers['X-CSRF-Token'] = session['csrf']
        pid, _ = app.state.store.create(session['user']['id'])
        project = {'id': pid, 'settings': Settings(engine='v2', bpm=120).model_dump(),
                   'segmentation': {'available': False},
                   'render': {'status': 'idle', 'video_url': None, 'error': None}}
        app.state.store.write(project)
        app.state.store.building.discard(pid)
        prefix = f'/api/projects/{pid}'
        assert client.put(prefix + '/settings', json={'bpm': 120, **paid_settings}).status_code == 402
        assert app.state.store.read(pid)['settings']['fps'] == 24
        # Existing/imported paid settings cannot bypass the render gate.
        project['settings'].update(paid_settings)
        app.state.store.write(project)
        assert client.post(prefix + '/render').status_code == 402
        assert client.get('/api/access').json()['remaining'] == 2
        assert not app.state.store.active
        monkeypatch.setattr('headbop.main.import_project', lambda raw: {
            'settings': project['settings'], 'schema_version': 2})
        assert client.post('/api/import', files={'file': ('project.xml', b'<project/>', 'application/xml')}).status_code == 402
        # A legitimately verified test order unlocks both quality controls.
        commerce = app.state.commerce
        commerce.config = CommerceConfig(True, True, 'https://pay.cakto.com.br/test', 'product-test', SECRET)
        event = approve(commerce, monkeypatch)
        verify(commerce, session['user']['id'], event)
        project['rig'] = {}
        app.state.store.write(project)
        monkeypatch.setattr('headbop.main.frames_for', lambda project: [])
        response = client.put(prefix + '/settings', json={'bpm': 120, **paid_settings})
        assert response.status_code == 200, response.text
