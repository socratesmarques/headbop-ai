"""Operational diagnostics never grant licenses, leak secrets or retry real mail."""

from concurrent.futures import ThreadPoolExecutor
import json
import smtplib
import ssl
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from headbop.auth import AuthStore
from headbop import preflight


@pytest.fixture
def configured(monkeypatch):
    for key, value in {
        "CAKTO_CLIENT_ID": "test-client", "CAKTO_CLIENT_SECRET": "secret-never-log",
        "SMTP_HOST": "smtp.example.test", "SMTP_USER": "test-smtp-user",
        "SMTP_PASSWORD": "secret-never-log", "SMTP_FROM": "headbop@example.test",
        "SMTP_PORT": "2525", "HEADBOP_PREFLIGHT_EMAIL_TO": "operator@example.test",
        "HEADBOP_COMMERCE_PREFLIGHT": "1", "HEADBOP_PREFLIGHT_EMAIL_RUN_ID": "",
        "CAKTO_ENABLED": "0",
    }.items():
        monkeypatch.setenv(key, value)


def test_cakto_checks_scope_without_reading_orders(configured, monkeypatch):
    calls = []

    class Unreadable(httpx.SyncByteStream):
        def __iter__(self):
            raise AssertionError("Diagnostic must not download customers/orders")

    def handle(request):
        calls.append(request)
        if request.url.path.endswith("token/"):
            assert request.content == b"client_id=test-client&client_secret=secret-never-log"
            return httpx.Response(200, json={"access_token": "private-token"})
        assert request.headers["Authorization"] == "Bearer private-token"
        assert request.url.path == "/public_api/orders/"
        return httpx.Response(200, stream=Unreadable())

    real_client = httpx.Client
    monkeypatch.setattr(preflight.httpx, "Client", lambda **kw: real_client(
        **kw, transport=httpx.MockTransport(handle)))
    assert preflight.check_cakto() == "ok"
    assert len(calls) == 2
    assert calls[0].method == "POST" and calls[1].method == "GET"


@pytest.mark.parametrize("status,expected", [(400, "token_rejected_400"), (401, "token_rejected_401"),
                                             (403, "token_rejected_403"),
                                             (500, "provider_error"), (302, "provider_error")])
def test_cakto_failure_has_no_response_data(configured, monkeypatch, status, expected):
    real_client = httpx.Client
    monkeypatch.setattr(preflight.httpx, "Client", lambda **kw: real_client(
        **kw, transport=httpx.MockTransport(lambda req: httpx.Response(
            status, text="secret-never-log"))))
    assert preflight.check_cakto() == expected


@pytest.fixture
def smtp(monkeypatch):
    class SMTP:
        calls = []
        messages = []
        error = None

        def __init__(self, host, port, timeout):
            assert port == 2525 and timeout <= 10
        def __enter__(self):
            return self
        def __exit__(self, *_):
            pass
        def starttls(self, context):
            assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
            self.calls.append("tls")
            if self.error:
                raise self.error
        def login(self, user, password):
            assert self.calls[-1] == "tls"
            self.calls.append("login")
        def send_message(self, message):
            assert self.calls[-1] == "login"
            self.messages.append(message)
            return {}
    monkeypatch.setattr(preflight.smtplib, "SMTP", SMTP)
    return SMTP


def test_smtp_auth_is_read_only_by_default(configured, smtp):
    assert preflight.check_smtp() == {"smtp": "ok", "email": "not_requested"}
    assert smtp.messages == []


def test_smtp_real_attempt_uses_tls_and_only_requested_recipient(configured, smtp):
    assert preflight.check_smtp(True) == {"smtp": "ok", "email": "accepted"}
    assert len(smtp.messages) == 1
    assert smtp.messages[0]["To"] == "operator@example.test"
    assert "não realiza cobrança" in smtp.messages[0].get_content()


@pytest.mark.parametrize("error,expected", [
    (ssl.SSLError("secret-never-log"), "tls_error"),
    (smtplib.SMTPAuthenticationError(535, b"secret-never-log"), "smtp_rejected_535"),
    (smtplib.SMTPAuthenticationError(525, b"secret-never-log"), "smtp_rejected_525"),
    (smtplib.SMTPAuthenticationError(450, b"secret-never-log"), "smtp_rejected_450"),
    (smtplib.SMTPAuthenticationError(999, b"secret-never-log"), "auth_failed"),
    (TimeoutError("secret-never-log"), "network_error"),
])
def test_smtp_failure_does_not_send_or_leak(configured, smtp, error, expected):
    smtp.error = error
    assert preflight.check_smtp(True) == {"smtp": expected, "email": "not_sent"}
    assert smtp.messages == []


@pytest.mark.parametrize("mailbox", ["a@example.test\nBcc: b@example.test", "", "x", "a@b"])
def test_invalid_recipient_never_sends(configured, smtp, monkeypatch, mailbox):
    monkeypatch.setenv("HEADBOP_PREFLIGHT_EMAIL_TO", mailbox)
    assert preflight.check_smtp(True)["smtp"] == "invalid_config"
    assert smtp.messages == []


def test_disabled_is_noop(configured, monkeypatch):
    monkeypatch.setenv("HEADBOP_COMMERCE_PREFLIGHT", "0")
    monkeypatch.setattr(preflight.subprocess, "run", lambda *a, **kw: pytest.fail("Must not run"))
    preflight.run_startup_checks(None)


def test_one_attempt_survives_restart_and_concurrent_startup(configured, monkeypatch, tmp_path):
    monkeypatch.setenv("HEADBOP_PREFLIGHT_EMAIL_RUN_ID", str(uuid4()))
    path = tmp_path / "auth.db"
    auth = AuthStore(path)
    commands = []

    def run(command, **kw):
        commands.append(command)
        assert kw["timeout"] == 40
        return SimpleNamespace(returncode=0, stdout=json.dumps(
            {"cakto": "ok", "smtp": "ok", "email": "accepted"}).encode())

    monkeypatch.setattr(preflight.subprocess, "run", run)
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda _: preflight.run_startup_checks(auth), range(4)))
    preflight.run_startup_checks(AuthStore(path))
    assert sum("--send-email" in cmd for cmd in commands) == 1
    assert preflight.os.environ["CAKTO_ENABLED"] == "0"


def test_timeout_is_not_retried_and_does_not_claim_delivery(configured, monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("HEADBOP_PREFLIGHT_EMAIL_RUN_ID", str(uuid4()))
    auth = AuthStore(tmp_path / "auth.db")
    commands = []

    def run(command, **kw):
        commands.append(command)
        raise subprocess.TimeoutExpired("secret-never-log", 40, output=b"secret-never-log")

    monkeypatch.setattr(preflight.subprocess, "run", run)
    preflight.run_startup_checks(auth)
    assert "email=unknown" in caplog.text
    preflight.run_startup_checks(auth)
    assert sum("--send-email" in cmd for cmd in commands) == 1
    assert "secret-never-log" not in caplog.text


def test_only_whitelisted_output_logged(configured, monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(preflight.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=b'{"cakto":"secret-never-log","smtp":{"secret":"secret-never-log"}}'))
    preflight.run_startup_checks(AuthStore(tmp_path / "auth.db"))
    assert "secret-never-log" not in caplog.text
    assert "cakto=unavailable smtp=unavailable" in caplog.text


@pytest.mark.parametrize("status", [401, 403])
def test_orders_permission_error_is_distinct_from_token_error(configured, monkeypatch, status):
    def handle(request):
        if request.url.path.endswith("token/"):
            return httpx.Response(200, json={"access_token": "private-token"})
        return httpx.Response(status, text="secret-never-log")
    real_client = httpx.Client
    monkeypatch.setattr(preflight.httpx, "Client", lambda **kw: real_client(
        **kw, transport=httpx.MockTransport(handle)))
    assert preflight.check_cakto() == f"orders_rejected_{status}"


def test_safe_error_codes_survive_logging_filter(configured, monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(preflight.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=b'{"cakto":"orders_rejected_403","smtp":"smtp_rejected_525"}'))
    preflight.run_startup_checks(AuthStore(tmp_path / "auth.db"))
    assert "cakto=orders_rejected_403 smtp=smtp_rejected_525" in caplog.text
