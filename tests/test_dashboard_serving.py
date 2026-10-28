from fastapi.testclient import TestClient

import backend.app.main as main_mod
from backend.app.core.config import Settings

SETTINGS = Settings(database_url="unused", jwt_secret="j" * 40, service_api_key="k" * 40)


def _app_with_dist(tmp_path, monkeypatch, factory, build: bool):
    if build:
        (tmp_path / "frontend" / "dist").mkdir(parents=True)
        (tmp_path / "frontend" / "dist" / "index.html").write_text("<html>NovaDoor dashboard</html>")
    fake = tmp_path / "backend" / "app" / "main.py"
    fake.parent.mkdir(parents=True)
    fake.write_text("")
    monkeypatch.setattr(main_mod, "__file__", str(fake))
    return main_mod.create_app(SETTINGS, factory)


def test_dashboard_is_served_when_built_and_api_still_wins(tmp_path, monkeypatch, factory):
    with TestClient(_app_with_dist(tmp_path, monkeypatch, factory, True)) as c:
        assert "NovaDoor dashboard" in c.get("/").text
        assert c.get("/api/health").json()["status"] == "ok"
        assert c.get("/api/employees").status_code == 401        # API routes are not shadowed by the static mount


def test_no_dashboard_mount_when_not_built(tmp_path, monkeypatch, factory):
    with TestClient(_app_with_dist(tmp_path, monkeypatch, factory, False)) as c:
        assert c.get("/").status_code == 404
        assert c.get("/api/health").status_code == 200
