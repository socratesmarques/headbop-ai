import io
import subprocess

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from headbop.showcase import MAX_VIDEO, video_range
from headbop.main import create_app


@pytest.fixture
def app(tmp_path, monkeypatch):
    for key, value in {
        "HEADBOP_ENV": "development", "HEADBOP_COMMERCE": "1",
        "HEADBOP_ANALYTICS_ENABLED": "1", "HEADBOP_ADMIN_EMAIL": "operator@example.com",
        "HEADBOP_PRIVACY_KEY": "test-private-key-32-characters-only",
        "SUPABASE_DB_URL": "", "HEADBOP_PUBLIC_ORIGIN": "", "CAKTO_ENABLED": "0",
    }.items():
        monkeypatch.setenv(key, value)
    return create_app(tmp_path / "data")


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "example.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
        "color=c=green:s=160x120:r=24:d=1", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path),
    ], check=True, timeout=20)
    return path.read_bytes()


def test_publication_otp_csrf_ranges_and_replace(app, sample, monkeypatch):
    codes = []
    monkeypatch.setattr(app.state.commerce, "send_code", lambda email, code: codes.append(code) or True)
    path = "/api/admin/showcase/1?title=Example"
    with TestClient(app) as client:
        assert client.get("/showcase").json() == {"videos": []}
        assert client.get("/api/admin/showcase").status_code == 401
        client.headers["Origin"] = "http://testserver"
        session = client.post("/api/auth/guest").json()
        client.headers["X-CSRF-Token"] = session["csrf"]
        headers = {"Content-Type": "video/mp4"}
        assert client.post(path, content=sample, headers=headers).status_code == 403
        challenge = client.post("/api/admin/request-code").json()["challenge"]
        session = client.post("/api/admin/verify", json={"challenge": challenge, "code": codes[0]}).json()
        client.headers["X-CSRF-Token"] = session["csrf"]
        assert client.post(path, content=sample, headers={**headers, "X-CSRF-Token": "bad"}).status_code == 403
        assert client.post(path, content=b"bad", headers=headers).status_code == 422
        assert client.post(path, content=b"x" * (MAX_VIDEO + 1), headers=headers).status_code == 413
        result = client.post(path, content=sample, headers=headers)
        assert result.status_code == 200, result.text
        item = result.json()["videos"][0]
        assert item["title"] == "Example"
        anonymous = TestClient(app)
        try:
            assert anonymous.get("/showcase").json()["videos"][0] == item
            assert anonymous.get(item["video_url"]).content == sample
            part = anonymous.get(item["video_url"], headers={"Range": "bytes=10-29"})
            assert part.status_code == 206 and part.content == sample[10:30]
            assert part.headers["content-range"] == f"bytes 10-29/{len(sample)}"
            assert anonymous.head(item["video_url"]).headers["content-length"] == str(len(sample))
            assert anonymous.get(item["video_url"], headers={"Range": "bytes=999999-"}).status_code == 416
            with Image.open(io.BytesIO(anonymous.get(item["poster_url"]).content)) as poster:
                assert poster.format == "JPEG" and max(poster.size) <= 480
            updated = client.post(path.replace("Example", "New"), content=sample, headers=headers).json()["videos"][0]
            assert updated["revision"] != item["revision"]
            assert anonymous.get(item["video_url"]).status_code == 404
            assert client.delete("/api/admin/showcase/1").status_code == 200
            assert anonymous.get("/showcase").json() == {"videos": []}
            assert anonymous.get(updated["video_url"]).status_code == 404
        finally:
            anonymous.close()
        assert client.post("/api/admin/logout", json={}).status_code == 204
        assert client.post(path, content=sample, headers=headers).status_code == 403


@pytest.mark.parametrize("header,expected", [(None, (0, 99)), ("bytes=20-", (20, 99)),
    ("bytes=-10", (90, 99)), ("bytes=10-200", (10, 99))])
def test_valid_ranges(header, expected):
    assert video_range(header, 100) == expected


@pytest.mark.parametrize("header", ["bytes=-0", "bytes=100-", "bytes=5-1", "bytes=0-1,3-4", "items=1-2"])
def test_invalid_ranges(header):
    with pytest.raises(ValueError):
        video_range(header, 100)
