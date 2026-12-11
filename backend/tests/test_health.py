from fastapi.testclient import TestClient

from app.main import app


def test_health():
    r = TestClient(app).get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_unknown_run_is_404():
    c = TestClient(app)
    assert c.get("/api/runs/doesnotexist").status_code == 404
    assert c.get("/api/runs/..%2F..%2Fetc").status_code == 404
    assert isinstance(c.get("/api/runs").json(), list)
