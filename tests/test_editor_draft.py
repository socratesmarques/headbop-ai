"""Draft media must stay short, project-owned and separate from official renders."""

import io
import wave

from fastapi.testclient import TestClient
from PIL import Image

from headbop.main import create_app


def test_draft_assets_owner_limit_and_no_preview_charge(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADBOP_ENV", "development")
    monkeypatch.setenv("HEADBOP_COMMERCE", "1")
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("HEADBOP_PUBLIC_ORIGIN", raising=False)
    app = create_app(tmp_path / "data")
    with TestClient(app) as owner:
        owner.headers["Origin"] = "http://testserver"
        session = owner.post("/api/auth/guest").json()
        user = session["user"]["id"]
        owner.headers["X-CSRF-Token"] = session["csrf"]
        store = app.state.store
        pid, path = store.create(user)
        with wave.open(str(path / "audio.wav"), "wb") as audio:
            audio.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            audio.writeframes(b"\0\0" * (10 * 22050))
        Image.new("RGBA", (64, 64), "green").save(path / "rig-body.png")
        store.write({"id": pid, "rig": {"available": True}, "render": {"status": "idle"}})
        store.building.discard(pid)
        base = f"/api/projects/{pid}"
        result = owner.get(base + "/draft-audio")
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        with wave.open(io.BytesIO(result.content), "rb") as audio:
            assert audio.getnframes() == 6 * 22050
        assert owner.get(base + "/draft-layer/body").status_code == 200
        assert owner.get(base + "/draft-layer/unknown").status_code == 404
        assert owner.get("/api/access").json()["remaining"] == 2
        other = TestClient(app)
        try:
            other.headers["Origin"] = "http://testserver"
            assert other.get(base + "/draft-audio").status_code == 401
            assert other.post("/api/auth/guest").status_code == 200
            assert other.get(base + "/draft-audio").status_code == 404
            assert other.get(base + "/draft-layer/body").status_code == 404
        finally:
            other.close()
        commerce = app.state.commerce
        for _ in range(2):
            job, _free = commerce.reserve(user, pid, "test-network", 60)
            commerce.finish(job, True)
        assert owner.get(base + "/draft-audio").status_code == 402
        assert owner.get(base + "/draft-layer/body").status_code == 402
        assert owner.get("/api/access").json()["remaining"] == 0
