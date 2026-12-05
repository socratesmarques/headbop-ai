"""Server-authoritative previews, durable payment inbox and email verification.

Production uses private Supabase Postgres. SQLite is only a local/test adapter.
No raw webhook, card data, IP address, OTP or session token is retained here.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import secrets
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx

from .database import SupabaseAuthStore
from .security import fail

LOG = logging.getLogger("headbop.commerce")
REVOKING = {"refund", "chargeback"}
EVENTS = REVOKING | {"purchase_approved", "purchase_refused", "pix_gerado", "pix_expirado",
                     "boleto_gerado", "picpay_gerado", "refund_requested"}
TERMINAL = {"refunded", "chargedback", "prechargeback", "MED", "canceled", "in_settlement"}


def normalized_email(value):
    if not isinstance(value, str) or not re.fullmatch(r"[^\s@]{1,64}@[^\s@]{1,190}\.[^\s@]{2,24}", value):
        raise ValueError("E-mail inválido.")
    return value.strip().casefold()


@dataclass
class CommerceConfig:
    enabled: bool
    payments: bool
    checkout: str
    product: str
    secret: str

    @classmethod
    def from_env(cls, environment):
        return cls(environment == "production" or os.getenv("HEADBOP_COMMERCE", "0") == "1",
                   os.getenv("CAKTO_ENABLED", "0") == "1", os.getenv("CAKTO_CHECKOUT_URL", ""),
                   os.getenv("CAKTO_PRODUCT_ID", ""), os.getenv("CAKTO_WEBHOOK_SECRET", ""))

    def validate(self, production, auth):
        if production:
            if not isinstance(auth, SupabaseAuthStore):
                raise ValueError("Production requires SUPABASE_DB_URL; local commercial state is unsafe")
            if len(os.getenv("HEADBOP_PRIVACY_KEY", "")) < 32:
                raise ValueError("Production requires a stable HEADBOP_PRIVACY_KEY of at least 32 characters")
            from psycopg.conninfo import conninfo_to_dict
            connection = conninfo_to_dict(os.environ["SUPABASE_DB_URL"])
            if connection.get("sslmode") != "verify-full":
                raise ValueError("SUPABASE_DB_URL requires sslmode=verify-full and the trusted CA")
        if self.payments:
            parsed = urlsplit(self.checkout)
            required = [self.product, self.secret, os.getenv("CAKTO_CLIENT_ID"),
                        os.getenv("CAKTO_CLIENT_SECRET"), os.getenv("SMTP_HOST"),
                        os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD"), os.getenv("SMTP_FROM"),
                        os.getenv("HEADBOP_SUPPORT_EMAIL"), os.getenv("HEADBOP_OPERATOR")]
            if (not all(required) or len(self.secret) < 32 or parsed.scheme != "https"
                    or parsed.hostname != "pay.cakto.com.br" or parsed.username
                    or parsed.password or parsed.fragment or parsed.port not in (None, 443)
                    or not parsed.path.strip("/")):
                raise ValueError("Configure official Cakto checkout, credentials, SMTP and business details before enabling sales")


class CaktoClient:
    """Read-only official API. No payment creation and no approval simulation."""
    def __init__(self):
        self.client = httpx.Client(base_url="https://api.cakto.com.br/public_api/", timeout=5,
                                   follow_redirects=False, limits=httpx.Limits(max_connections=2))
        self.token = None
        self.expires = 0
        self.lock = threading.Lock()

    def order(self, order_id):
        order_id = str(UUID(order_id))  # Cannot escape the fixed API origin/path.
        with self.lock:
            if not self.token or time.time() >= self.expires:
                response = self.client.post("token/", data={
                    "client_id": os.environ["CAKTO_CLIENT_ID"],
                    "client_secret": os.environ["CAKTO_CLIENT_SECRET"],
                })
                response.raise_for_status()
                data = response.json()
                self.token = data["access_token"]
                self.expires = time.time() + min(float(data["expires_in"]), 36000) - 60
            response = self.client.get(f"orders/{order_id}/", headers={"Authorization": f"Bearer {self.token}"})
            if response.status_code == 401:
                self.token = None
            response.raise_for_status()
            return response.json()


class Commerce:
    def __init__(self, auth, config):
        self.auth, self.config = auth, config
        self.clock = auth.clock
        self.cakto = CaktoClient()
        self.processing = threading.Lock()
        if config.enabled and not isinstance(auth, SupabaseAuthStore):
            with auth._connect() as db:
                db.executescript(Path(__file__).with_name("commerce.sql").read_text())

    @contextmanager
    def transaction(self):
        with self.auth._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except Exception:
                db.rollback()
                raise

    def _premium(self, db, user_id):
        return db.execute("""SELECT 1 FROM license_access a JOIN licenses l ON l.order_id=a.order_id
                          JOIN users u ON u.id=a.user_id
                          WHERE a.user_id=? AND l.active=1 AND u.disabled=0 LIMIT 1""", (user_id,)).fetchone() is not None

    def access(self, user_id):
        if not self.config.enabled:
            return {"premium": True, "remaining": None, "payments_available": False, "commercial": False}
        with self.auth._connect() as db:
            premium = self._premium(db, user_id)
            used = db.execute("SELECT count(*) AS n FROM preview_jobs WHERE user_id=? AND free=1 AND state='succeeded'", (user_id,)).fetchone()["n"]
        return {"premium": premium, "remaining": None if premium else max(0, 2 - used),
                "payments_available": self.config.payments, "commercial": True}

    def require_premium(self, user_id):
        if not self.access(user_id)["premium"]:
            fail(402, "premium_required")

    def reserve(self, user_id, project_id, peer, ttl):
        if not self.config.enabled:
            return None, False
        now, job_id = self.clock(), uuid4().hex
        # Day-scoped HMAC limits cookie resets without storing addresses or fingerprints.
        network = self.auth.private_hash(f"preview:{int(now // 86400)}:{peer}")
        with self.transaction() as db:
            db.execute("UPDATE preview_jobs SET state='failed' WHERE state='reserved' AND expires_at<=?", (now,))
            free = not self._premium(db, user_id)
            if free:
                count = db.execute("""SELECT count(*) AS n FROM preview_jobs
                    WHERE user_id=? AND free=1 AND state IN ('reserved','succeeded')""", (user_id,)).fetchone()["n"]
                if count >= 2:
                    fail(402, "preview_limit")
                network_count = db.execute("""SELECT count(*) AS n FROM preview_jobs
                    WHERE network_hash=? AND free=1 AND state IN ('reserved','succeeded')""", (network,)).fetchone()["n"]
                if network_count >= 6:
                    fail(429, "preview_network_limit", seconds=max(1, int(86400 - now % 86400)))
            db.execute("INSERT INTO preview_jobs VALUES(?,?,?,?,?,?,?,?)",
                       (job_id, user_id, project_id, network, "reserved", int(free), now, now + ttl))
        return job_id, free

    def finish(self, job_id, success):
        if job_id is None:
            return
        with self.transaction() as db:
            row = db.execute("SELECT state,expires_at FROM preview_jobs WHERE id=?", (job_id,)).fetchone()
            # A failed worker may have lost the commit acknowledgement after SQL
            # succeeded. Compensate that charge too; failure is idempotent. This
            # internal operation is never exposed as a client-controlled endpoint.
            if not success:
                db.execute("UPDATE preview_jobs SET state='failed' WHERE id=?", (job_id,))
                return
            if row is None or row["state"] != "reserved" or row["expires_at"] <= self.clock():
                raise RuntimeError("Expired or finalized preview reservation")
            db.execute("UPDATE preview_jobs SET state=? WHERE id=?", ("succeeded" if success else "failed", job_id))

    def require_completed(self, job_id):
        if not self.config.enabled:
            return
        with self.auth._connect() as db:
            row = db.execute("SELECT state FROM preview_jobs WHERE id=?", (job_id,)).fetchone()
        if row is None or row["state"] != "succeeded":
            fail(409, "render_failed")

    def receive(self, raw, timestamp, signature):
        if not self.config.enabled or not self.config.payments:
            fail(503, "payments_unavailable")
        try:
            if not re.fullmatch(r"\d{1,12}", timestamp) or abs(self.clock() - int(timestamp)) > 300:
                raise ValueError
            digest = hmac.new(self.config.secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
            if not any(hmac.compare_digest(part.strip(), "v1=" + digest) for part in signature.split(",")):
                raise ValueError
        except (ValueError, TypeError):
            fail(401, "invalid_webhook")
        try:
            payload = json.loads(raw)
            event = payload["event"]
            if event not in EVENTS:
                return
            entries = payload["data"] if isinstance(payload["data"], list) else [payload["data"]]
            if not 1 <= len(entries) <= 50:
                raise ValueError
            records = []
            for data in entries:
                order_id = str(UUID(data["id"]))
                # Semantics, not delivery timestamp: duplicate retries do not create new work.
                identity = json.dumps([event, order_id, data.get("status"), data.get("paidAt"),
                                       data.get("refundedAt"), data.get("chargedbackAt")], sort_keys=True)
                event_id = hashlib.sha256(identity.encode()).hexdigest()
                records.append((event_id, order_id))
        except (ValueError, TypeError, KeyError, AttributeError):
            fail(422, "invalid_webhook")
        with self.transaction() as db:
            for event_id, order_id in records:
                db.execute("""INSERT INTO webhook_events VALUES(?,?,?,'received',0,?,?,NULL)
                              ON CONFLICT(id) DO NOTHING""", (event_id, order_id, event, self.clock(), self.clock()))
                if event in REVOKING:
                    db.execute("UPDATE licenses SET active=0,revoked_at=?,updated_at=? WHERE order_id=?",
                               (self.clock(), self.clock(), order_id))

    def process_pending(self):
        if not self.config.enabled or not self.config.payments or not self.processing.acquire(False):
            return
        try:
            with self.auth._connect() as db:
                pending = db.execute("""SELECT * FROM webhook_events WHERE state='received' AND next_attempt<=?
                                      ORDER BY created_at LIMIT 10""", (self.clock(),)).fetchall()
            for event in pending:
                try:
                    self.apply_order(event["id"], self.cakto.order(event["order_id"]))
                except Exception:
                    # Never log provider responses/URLs, addresses or request bodies.
                    LOG.warning("Payment reconciliation deferred for event %s", event["id"])
                    with self.transaction() as db:
                        db.execute("UPDATE webhook_events SET attempts=attempts+1,next_attempt=? WHERE id=?",
                                   (self.clock() + min(3600, 15 * 2 ** min(event["attempts"], 8)), event["id"]))
        finally:
            self.processing.release()

    def apply_order(self, event_id, data):
        """Only called with an authenticated server-to-server order response."""
        try:
            order_id = str(UUID(data["id"]))
            product = data["product"]["id"]
            amount = Decimal(str(data["amount"])) * 100
            base_amount = Decimal(str(data["baseAmount"])) * 100
            discount = Decimal(str(data.get("discount") or "0"))
            valid = (product == self.config.product and data["currency"] == "BRL"
                     and amount.is_finite() and base_amount.is_finite() and discount.is_finite()
                     and amount == 1599 and base_amount == 1500 and discount == 0
                     and data["product"]["type"] == "unique"
                     and not data.get("subscription") and not data.get("smart_installment"))
            email = normalized_email(data["customer"]["email"])
            reference = data["refId"]
            status = data["status"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", reference) or not isinstance(status, str):
                raise ValueError
        except (KeyError, TypeError, InvalidOperation):
            raise ValueError("Invalid provider order") from None
        now = self.clock()
        with self.transaction() as db:
            event = db.execute("SELECT * FROM webhook_events WHERE id=?", (event_id,)).fetchone()
            if event is None or event["order_id"] != order_id:
                raise ValueError("Order mismatch")
            if event["state"] != "received":
                return
            if not valid:
                db.execute("UPDATE webhook_events SET state='ignored',processed_at=? WHERE id=?", (now, event_id))
                return
            previous = db.execute("SELECT status FROM orders WHERE id=?", (order_id,)).fetchone()
            revoked = db.execute("SELECT 1 FROM webhook_events WHERE order_id=? AND event IN ('refund','chargeback') LIMIT 1", (order_id,)).fetchone()
            if revoked or (previous and previous["status"] in TERMINAL):
                status = previous["status"] if previous and previous["status"] in TERMINAL else "refunded"
            db.execute("""INSERT INTO orders VALUES(?,?,?,?,?,'BRL',?,?) ON CONFLICT(id) DO UPDATE SET
                status=excluded.status,checked_at=excluded.checked_at""", (order_id, reference, email, status, int(amount), product, now))
            db.execute("""INSERT INTO licenses VALUES(?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET
                active=excluded.active,revoked_at=excluded.revoked_at,updated_at=excluded.updated_at""",
                       (order_id, int(status == "paid"), None if status == "paid" else now, now))
            db.execute("UPDATE webhook_events SET state='processed',processed_at=? WHERE id=?", (now, event_id))

    def challenge(self, user_id, email, reference):
        email = normalized_email(email)
        challenge, code = secrets.token_urlsafe(32), f"{secrets.randbelow(100000000):08d}"
        with self.transaction() as db:
            order = db.execute("""SELECT o.id FROM orders o JOIN licenses l ON l.order_id=o.id
                                 WHERE o.email=? AND (o.reference=? OR o.id=?) AND l.active=1""",
                               (email, reference, reference)).fetchone()
            db.execute("UPDATE recovery_challenges SET consumed=1 WHERE user_id=?", (user_id,))
            db.execute("INSERT INTO recovery_challenges VALUES(?,?,?,?,?,0,0)",
                       (challenge, user_id, order["id"] if order else None,
                        self.auth.private_hash(f"otp:{challenge}:{code}"), self.clock() + 600))
        return challenge, (email, code) if order else None

    def verify(self, user_id, challenge, code):
        valid = False
        with self.transaction() as db:
            row = db.execute("SELECT * FROM recovery_challenges WHERE id=? AND user_id=?", (challenge, user_id)).fetchone()
            if row and not row["consumed"] and row["attempts"] < 5 and row["expires_at"] > self.clock():
                db.execute("UPDATE recovery_challenges SET attempts=attempts+1 WHERE id=?", (challenge,))
                valid = (row["order_id"] is not None and hmac.compare_digest(
                    row["code_hash"], self.auth.private_hash(f"otp:{challenge}:{code}")))
                if valid:
                    active = db.execute("SELECT active FROM licenses WHERE order_id=?", (row["order_id"],)).fetchone()
                    valid = active is not None and active["active"] == 1
                if valid:
                    db.execute("UPDATE recovery_challenges SET consumed=1 WHERE id=?", (challenge,))
                    db.execute("""INSERT INTO license_access VALUES(?,?,?) ON CONFLICT(user_id,order_id)
                                DO UPDATE SET verified_at=excluded.verified_at""", (user_id, row["order_id"], self.clock()))
        if not valid:
            fail(400, "invalid_recovery_code")

    @staticmethod
    def send_code(email, code):
        message = EmailMessage()
        message["From"], message["To"] = os.environ["SMTP_FROM"], email
        message["Subject"] = "Seu código de acesso ao Headbop"
        message.set_content(f"Seu código Headbop: {code}\nVálido por 10 minutos. Não compartilhe este código.\nSe não solicitou acesso, ignore esta mensagem.")
        try:
            with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=10) as smtp:
                smtp.starttls(context=ssl.create_default_context())
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(message)
            return True
        except Exception:
            LOG.warning("Recovery email delivery failed; user can request a new code")
            return False

    def cleanup(self):
        with self.transaction() as db:
            now = self.clock()
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM rate_limits WHERE expires_at<=?", (now,))
            db.execute("DELETE FROM recovery_challenges WHERE expires_at<=?", (now,))
            db.execute("UPDATE preview_jobs SET state='failed' WHERE state='reserved' AND expires_at<=?", (now,))
            # Keep successful counts; remove expired network identifiers after 48h.
            db.execute("UPDATE preview_jobs SET network_hash='' WHERE created_at<? AND network_hash<>''", (now - 172800,))
            db.execute("DELETE FROM preview_jobs WHERE state='failed' AND created_at<?", (now - 7 * 86400,))
