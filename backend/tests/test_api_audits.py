"""Audit API: create, run (scripted planner, rules-only detectors), list findings, review them."""
from fastapi.testclient import TestClient

from app import audit, main
from app.agent import runner
from tests.test_detectors import pick_tshirt

c = TestClient(main.app)


def test_create_validates_input(monkeypatch):
    monkeypatch.setattr(main, "start_audit", lambda i: None)
    assert c.post("/api/audits", json={"url": "not a url", "flows": ["purchase"]}).status_code == 422
    assert c.post("/api/audits", json={"url": "http://x.test", "flows": ["hack"]}).status_code == 422
    assert c.post("/api/audits", json={"url": "http://x.test", "flows": []}).status_code == 422
    r = c.post("/api/audits", json={"url": "http://x.test", "flows": ["purchase", "purchase"]})
    assert r.status_code == 201 and r.json()["status"] == "queued" and r.json()["flows"] == ["purchase"]


def test_audit_end_to_end(monkeypatch, shop_url, tmp_path):
    started = []
    monkeypatch.setattr(main, "start_audit", started.append)
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    a = c.post("/api/audits", json={"url": shop_url, "flows": ["purchase"], "goal": "cheapest T-shirt"}).json()
    assert started == [a["id"]]
    audit.execute(a["id"], plan=pick_tshirt, llm=None, delay_s=0, probe_wait_s=2)

    got = c.get(f"/api/audits/{a['id']}").json()
    assert got["status"] == "done", got["error"]
    assert got["prompt_version"] and got["temperature"] == 0 and got["llm_model"]  # NFR-7
    assert got["flow_runs"][0]["stop_reason"].startswith("payment guard")
    assert got["findings_by_category"].get("drip_pricing") == 3

    steps = c.get(f"/api/audits/{a['id']}/steps").json()[0]["steps"]
    assert steps[0]["screenshot"].startswith("/files/runs/") and steps[-1]["url"].endswith("/payment")

    fs = c.get(f"/api/audits/{a['id']}/findings", params={"category": "drip_pricing"}).json()
    assert all(f["review_status"] == "needs_review" and f["evidence"] for f in fs)
    r = c.patch(f"/api/findings/{fs[0]['id']}", json={"review_status": "confirmed", "review_note": "fee at checkout"})
    assert r.json()["review_status"] == "confirmed"
    assert [f["id"] for f in c.get(f"/api/audits/{a['id']}/findings", params={"status": "confirmed"}).json()] == [fs[0]["id"]]
    assert c.patch(f"/api/findings/{fs[0]['id']}", json={"review_status": "maybe"}).status_code == 422
    assert c.patch("/api/findings/999999", json={"review_status": "confirmed"}).status_code == 404
    assert c.get("/api/audits/999999").status_code == 404
