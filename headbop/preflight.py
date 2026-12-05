"""Operator-only connection checks; never grant access or expose provider responses."""

import json
import logging
import os
import re
import smtplib
import ssl
import subprocess
import sys
from email.message import EmailMessage
from uuid import UUID

import httpx

LOG = logging.getLogger("headbop")
STATUSES = frozenset({
    "ok", "missing_config", "auth_failed", "provider_error", "network_error",
    "tls_error", "invalid_config", "not_requested", "accepted", "refused",
    "already_attempted", "not_sent", "unavailable", "timeout", "unknown",
    "token_rejected_400", "token_rejected_401", "token_rejected_403",
    "orders_rejected_401", "orders_rejected_403",
    "smtp_rejected_450", "smtp_rejected_454", "smtp_rejected_525",
    "smtp_rejected_534", "smtp_rejected_535",
})


def email_target():
    """Plain mailbox only: operator settings must not inject message headers."""
    target = os.getenv("HEADBOP_PREFLIGHT_EMAIL_TO", "")
    if len(target) > 254 or not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", target):
        return None
    if any(c in target for c in "\r\n"):
        return None
    return target


def check_cakto():
    if not all(os.getenv(k) for k in ("CAKTO_CLIENT_ID", "CAKTO_CLIENT_SECRET")):
        return "missing_config"
    try:
        with httpx.Client(base_url="https://api.cakto.com.br/public_api/",
                          timeout=5, follow_redirects=False) as client:
            response = client.post("token/", data={
                "client_id": os.environ["CAKTO_CLIENT_ID"],
                "client_secret": os.environ["CAKTO_CLIENT_SECRET"],
            })
            if response.status_code in (400, 401, 403):
                return f"token_rejected_{response.status_code}"
            if response.status_code != 200:
                return "provider_error"
            token = response.json().get("access_token")
            if not isinstance(token, str) or not token:
                return "provider_error"
            # Check read-orders permission without downloading or logging orders/PII.
            with client.stream("GET", "orders/", params={"page_size": 1},
                               headers={"Authorization": f"Bearer {token}"}) as orders:
                if orders.status_code in (401, 403):
                    return f"orders_rejected_{orders.status_code}"
                return "ok" if orders.status_code == 200 else "provider_error"
    except (httpx.HTTPError, OSError):
        return "network_error"
    except (ValueError, TypeError, AttributeError):
        return "provider_error"


def check_smtp(send_email=False):
    report = {"smtp": "missing_config", "email": "not_sent" if send_email else "not_requested"}
    if not all(os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")):
        return report
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        if not 1 <= port <= 65535 or (send_email and not email_target()):
            report["smtp"] = "invalid_config"
            return report
        with smtplib.SMTP(os.environ["SMTP_HOST"], port, timeout=5) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            report["smtp"] = "ok"
            if send_email:
                message = EmailMessage()
                message["From"] = os.environ["SMTP_FROM"]
                message["To"] = email_target()
                message["Subject"] = "Headbop — teste de entrega de e-mail"
                message.set_content(
                    "Este é o único e-mail de teste autorizado do Headbop.\n\n"
                    "A conexão segura com o serviço de e-mail foi estabelecida. "
                    "Confirme no atendimento se esta mensagem chegou à caixa de entrada "
                    "ou ao spam.\n\nEste teste não realiza cobrança, não contém código "
                    "de acesso e não libera funcionalidades premium.\n"
                )
                report["email"] = "unknown"
                refused = smtp.send_message(message)
                report["email"] = "refused" if refused else "accepted"
    except smtplib.SMTPAuthenticationError as exc:
        # Fixed numeric codes distinguish credential/IP/account failures. Never
        # expose smtp_error: server responses may echo credentials or addresses.
        report["smtp"] = (f"smtp_rejected_{exc.smtp_code}"
                          if exc.smtp_code in (450, 454, 525, 534, 535) else "auth_failed")
    except ssl.SSLError:
        report["smtp"] = "tls_error"
    except smtplib.SMTPRecipientsRefused:
        report["email"] = "refused"
    except smtplib.SMTPException:
        # An SMTP QUIT failure after DATA does not undo server acceptance.
        if report["email"] != "accepted":
            report["smtp"] = "provider_error"
    except (OSError, TimeoutError):
        if report["email"] != "accepted":
            report["smtp"] = "network_error"
    except ValueError:
        report["smtp"] = "invalid_config"
    return report


def run_startup_checks(auth):
    """Opt-in, hard deadline, no public endpoint, no exception/credential logs.

    Reserve the operator's email attempt before any external I/O. A crash or
    ambiguous SMTP result is NOT retried, even after restart. A fresh run ID
    requires explicit authorization for another real email.
    """
    if os.getenv("HEADBOP_COMMERCE_PREFLIGHT") != "1":
        return
    send_email = False
    email_status = "not_requested"
    run_id = os.getenv("HEADBOP_PREFLIGHT_EMAIL_RUN_ID", "")
    if run_id:
        try:
            run_id = str(UUID(run_id))
            if not email_target():
                raise ValueError("Invalid mailbox")
            # Existing durable rate buckets provide atomic at-most-once admission.
            # No email address is persisted. Keep the privacy key stable.
            retry = auth.consume_rate(f"operator:preflight-email:{run_id}", 1, 10 * 365 * 86400)
            send_email = retry == 0
            email_status = "unknown" if send_email else "already_attempted"
        except ValueError:
            email_status = "invalid_config"
        except Exception:
            email_status = "unavailable"
    result = {"cakto": "unavailable", "smtp": "unavailable", "email": email_status}
    try:
        command = [sys.executable, "-m", "headbop.preflight"]
        if send_email:
            command.append("--send-email")
        process = subprocess.run(command, capture_output=True, timeout=40, check=False)
        if process.returncode == 0:
            payload = json.loads(process.stdout)
            for key in ("cakto", "smtp", "email"):
                value = payload.get(key)
                if isinstance(value, str) and value in STATUSES and (key != "email" or send_email):
                    result[key] = value
    except subprocess.TimeoutExpired:
        result.update(cakto="timeout", smtp="timeout")
    except Exception:
        pass
    LOG.warning("Commerce preflight: cakto=%s smtp=%s email=%s (sales setting unchanged)",
                result["cakto"], result["smtp"], result["email"])


if __name__ == "__main__":
    # Sending is authorized only by the parent after its durable reservation.
    print(json.dumps({"cakto": check_cakto(), **check_smtp("--send-email" in sys.argv[1:])}))
