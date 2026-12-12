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
    totals = [st["total"] for st in steps if st["total"] is not None]
    assert totals[0] == 499 and totals[-1] == 736  # price drift: product price, then the payable total

    fs = c.get(f"/api/audits/{a['id']}/findings", params={"category": "drip_pricing"}).json()
    assert all(f["review_status"] == "needs_review" and f["evidence"] for f in fs)
    r = c.patch(f"/api/findings/{fs[0]['id']}", json={"review_status": "confirmed", "review_note": "fee at checkout"})
    assert r.json()["review_status"] == "confirmed"
    assert [f["id"] for f in c.get(f"/api/audits/{a['id']}/findings", params={"status": "confirmed"}).json()] == [fs[0]["id"]]
    assert c.patch(f"/api/findings/{fs[0]['id']}", json={"review_status": "maybe"}).status_code == 422
    assert c.patch("/api/findings/999999", json={"review_status": "confirmed"}).status_code == 404
    assert c.get("/api/audits/999999").status_code == 404


def test_progress_stop_and_websocket(monkeypatch, shop_url, tmp_path):
    from app import progress
    monkeypatch.setattr(main, "start_audit", lambda i: None)
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    a = c.post("/api/audits", json={"url": shop_url, "flows": ["purchase", "subscription"]}).json()
    seen = []
    real = progress.tracker

    def tracker(audit_id):  # ask to stop once the third step is recorded
        inner = real(audit_id)

        def on_step(run, step):
            seen.append(step["index"])
            if len(seen) == 3:
                c.post(f"/api/audits/{audit_id}/stop")
            return inner(run, step)
        return on_step
    monkeypatch.setattr(progress, "tracker", tracker)
    audit.execute(a["id"], plan=pick_tshirt, llm=None, delay_s=0, probe_wait_s=1)

    got = c.get(f"/api/audits/{a['id']}").json()
    assert [r["flow"] for r in got["flow_runs"]] == ["purchase"]  # the second flow never started
    assert got["flow_runs"][0]["stop_reason"] == "stopped by the user" and got["flow_runs"][0]["steps"] == 3
    with c.websocket_connect(f"/ws/audits/{a['id']}") as ws:
        ev = ws.receive_json()
    assert ev["status"] == "done" and ev["progress"]["step"] == 3 and ev["progress"]["screenshot"].endswith(".png")
    assert ev["progress"]["log"] and c.post("/api/audits/999999/stop").status_code == 404


def test_export_compare_probes(monkeypatch, shop_url, clean_shop_url, tmp_path):
    monkeypatch.setattr(main, "start_audit", lambda i: None)
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    ids = []
    for url in (shop_url, clean_shop_url):  # "before the fix" on the dark shop, "after" on the clean one
        ids.append(c.post("/api/audits", json={"url": url, "flows": ["purchase"]}).json()["id"])
        audit.execute(ids[-1], plan=pick_tshirt, llm=None, delay_s=0, probe_wait_s=1)
    dark = c.get(f"/api/audits/{ids[0]}").json()
    assert dark["flow_runs"][0]["effort"] >= 3

    csv_text = c.get(f"/api/audits/{ids[0]}/export", params={"format": "csv"}).text
    assert csv_text.splitlines()[0].startswith("id,ccpa_category") and len(csv_text.splitlines()) == dark["findings"] + 1
    assert len(c.get(f"/api/audits/{ids[0]}/export", params={"format": "json"}).json()) == dark["findings"]

    probes = c.get(f"/api/audits/{ids[0]}/probes").json()
    assert probes and all(p["before"] and len(p["screenshots"]) == 3 for p in probes)

    cmp = c.get("/api/compare", params={"a": ids[0], "b": ids[1]}).json()
    assert not cmp["new"] and not cmp["unchanged"] and len(cmp["fixed"]) == dark["findings"]


def test_summary_and_pdf_report(monkeypatch, shop_url, tmp_path):
    monkeypatch.setattr(main, "start_audit", lambda i: None)
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    a = c.post("/api/audits", json={"url": shop_url, "flows": ["purchase"]}).json()
    assert c.post(f"/api/audits/{a['id']}/report").status_code == 409  # not run yet
    audit.execute(a["id"], plan=pick_tshirt, llm=None, delay_s=0, probe_wait_s=1)

    cards = {k["key"]: k for k in c.get(f"/api/audits/{a['id']}/summary").json()}
    assert len(cards) == 13 and cards["drip_pricing"]["status"] == "found"
    assert cards["subscription_trap"]["status"] == "not_tested"  # needs the sign-up and cancel flows
    assert cards["saas_billing"]["note"] == "out of scope"

    fs = c.get(f"/api/audits/{a['id']}/findings").json()
    c.patch(f"/api/findings/{fs[0]['id']}", json={"review_status": "false_positive"})
    pdf = c.post(f"/api/audits/{a['id']}/report").json()["pdf"]
    from pathlib import Path
    data = (Path(tmp_path) / "audits" / str(a["id"]) / "report.pdf").read_bytes()
    assert pdf.endswith("report.pdf") and data.startswith(b"%PDF") and len(data) > 20_000  # has screenshots


def test_login_session_is_used_by_the_audit(monkeypatch, shop_url, tmp_path):
    from app import session
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    started = []
    monkeypatch.setattr(main, "start_audit", started.append)
    a = c.post("/api/audits", json={"url": shop_url, "flows": ["cancellation"], "start": False}).json()
    assert started == [] and c.get(f"/api/audits/{a['id']}/session").json() == {"open": False, "saved": False}

    def log_in(page):  # stands in for the user: become a Plus member, then close the window
        page.request.post(f"{shop_url}/plus/subscribe")
        page.close()
    session.capture(a["id"], shop_url, headless=True, on_open=log_in)
    assert c.get(f"/api/audits/{a['id']}/session").json()["saved"]

    assert c.post(f"/api/audits/{a['id']}/start").status_code == 202 and started == [a["id"]]
    audit.execute(a["id"], plan=pick_tshirt, llm=None, delay_s=0, probe_wait_s=1)
    run = c.get(f"/api/audits/{a['id']}").json()["flow_runs"][0]
    assert run["stop_reason"] == "goal reached: page says 'Not active'"  # it was subscribed thanks to the session
    assert c.post(f"/api/audits/{a['id']}/start").status_code == 409
