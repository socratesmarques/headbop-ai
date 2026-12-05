import io
import json
import subprocess
import time

from fastapi.testclient import TestClient
import numpy as np
import pytest
import soundfile as sf

from headbop.main import create_app
from test_api import media as media, upload
from test_commerce import approve, verify


@pytest.fixture
def commercial(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADBOP_ENV", "development")
    monkeypatch.setenv("HEADBOP_COMMERCE", "1")
    monkeypatch.delenv("HEADBOP_PUBLIC_ORIGIN", raising=False)
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    app = create_app(tmp_path / "data")
    with TestClient(app) as client:
        client.headers["Origin"] = "http://testserver"
        session = client.post("/api/auth/guest").json()
        client.headers["X-CSRF-Token"] = session["csrf"]
        yield client, session


def wait_render(client, prefix):
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        result = client.get(prefix + "/render").json()
        if result.get("status") in {"ready", "error"}:
            return result
        time.sleep(0.1)
    pytest.fail("Render did not finish")


def test_two_real_previews_and_full_export_after_verified_purchase(commercial, media, monkeypatch):
    client, session = commercial
    audio, sr = sf.read(io.BytesIO(media[1]))
    longer = io.BytesIO()
    sf.write(longer, np.tile(audio, 2), sr, format="WAV")
    project = upload(client, (media[0], longer.getvalue()))
    prefix = f"/api/projects/{project['id']}"
    for expected in (1, 0):
        assert client.post(prefix + "/render").status_code == 202
        result = wait_render(client, prefix)
        assert result["status"] == "ready", result
        assert result["preview_only"]
        assert client.get(result["video_url"]).status_code == 200
        assert client.get(prefix + "/video?download=false").status_code == 402
        assert client.get(prefix + "/video?download=true").status_code == 402
        assert client.get(prefix + "/export").status_code == 402
        assert client.get("/api/access").json()["remaining"] == expected
        # Returning an existing completed preview does not charge again.
        assert client.post(prefix + "/render").status_code == 202
        assert client.get("/api/access").json()["remaining"] == expected
        if expected:
            assert (
                client.put(
                    prefix + "/settings", json={**project["settings"], "intensity": 1.1}
                ).status_code
                == 200
            )
    path = client.app.state.store.path(project["id"])
    metadata = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(path / "preview.mp4"),
            ]
        )
    )
    assert 5.9 <= float(metadata["format"]["duration"]) <= 6.1
    assert not (path / "video.mp4").exists()
    assert client.put(prefix + "/settings", json=project["settings"]).status_code == 200
    assert client.post(prefix + "/render").status_code == 402
    assert client.post(prefix + "/render?full=true").status_code == 402
    commerce = client.app.state.commerce
    commerce.config.payments = True
    commerce.config.product = "product-test"
    commerce.config.secret = "test-webhook-secret-not-for-production-123456"
    event = approve(commerce, monkeypatch)
    verify(commerce, session["user"]["id"], event)
    assert client.get(prefix + "/export").status_code == 200
    assert client.post(prefix + "/render?full=true").status_code == 202
    result = wait_render(client, prefix)
    assert result["status"] == "ready" and not result["preview_only"], result
    assert client.get(prefix + "/video?download=true").status_code == 200
    metadata = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(path / "video.mp4"),
            ]
        )
    )
    assert 7.9 <= float(metadata["format"]["duration"]) <= 8.1


def test_render_failure_and_cancel_release_allowance(commercial, media, monkeypatch):
    client, _ = commercial
    project = upload(client, media)
    prefix = f"/api/projects/{project['id']}"

    def fail_render(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr("headbop.main.run_render_job", fail_render)
    assert client.post(prefix + "/render").status_code == 202
    assert wait_render(client, prefix)["status"] == "error"
    assert client.get("/api/access").json()["remaining"] == 2

    def cancellable(*args, cancel_event, **kwargs):
        assert cancel_event.wait(10)
        raise RuntimeError("Canceled")

    monkeypatch.setattr("headbop.main.run_render_job", cancellable)
    assert client.post(prefix + "/render").status_code == 202
    assert client.post(prefix + "/render/cancel").status_code == 202
    assert wait_render(client, prefix)["status"] == "error"
    assert client.get("/api/access").json()["remaining"] == 2


def test_email_recovery_rotates_session_and_keeps_projects(commercial, media, monkeypatch):
    client, original = commercial
    project = upload(client, media)
    commerce = client.app.state.commerce
    commerce.config.payments = True
    commerce.config.product = "product-test"
    commerce.config.secret = "test-webhook-secret-not-for-production-123456"
    event = approve(commerce, monkeypatch)
    deliveries = []
    monkeypatch.setattr(commerce, "send_code", lambda email, code: deliveries.append((email, code)))
    result = client.post(
        "/api/access/recover", json={"email": "buyer@example.com", "order": event["data"]["refId"]}
    )
    assert result.status_code == 202
    assert "code" not in result.json() and len(deliveries) == 1
    old_token = client.cookies.get("headbop_session")
    result = client.post(
        "/api/access/verify",
        json={"challenge": result.json()["challenge"], "code": deliveries[0][1]},
    )
    assert result.status_code == 200
    assert result.json()["user"]["id"] == original["user"]["id"]
    assert result.json()["csrf"] != original["csrf"]
    assert client.cookies.get("headbop_session") != old_token
    assert commerce.auth.get_session(old_token) is None
    assert client.get("/api/access").json()["premium"]
    assert client.get(f"/api/projects/{project['id']}").status_code == 200
