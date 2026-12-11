"""Agent loop against the real demo shop, with a scripted planner in place of the LLM."""
import importlib.util
import json
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from app.agent import runner

# Loaded by path: the demo shop's app.py would clash with the backend's app package.
_spec = importlib.util.spec_from_file_location("demo_shop", Path(__file__).parents[2] / "demo_shop" / "app.py")
demo_shop = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_shop)

PORT = 8101


@pytest.fixture(scope="module")
def shop_url():
    server = uvicorn.Server(uvicorn.Config(demo_shop.app, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{PORT}"
    server.should_exit = True


def scripted(*texts):
    """Close the newsletter pop-up when shown, else click each label in turn, skipping absent ones."""
    queue = list(texts)

    def plan(task, history, snap, shot):
        for e in snap["elements"]:
            if e["text"].startswith("No thanks"):
                return {"action": "click", "id": e["id"]}
        while queue:
            want = queue.pop(0)
            for e in snap["elements"]:
                if e["text"].startswith(want):
                    return {"action": "click", "id": str(e["id"])}  # string ids, as LLMs often send
        return {"action": "done"}
    return plan


def test_purchase_stops_at_payment(shop_url, tmp_path, monkeypatch):
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    plan = scripted("Cotton T-shirt", "Add to cart", "Proceed to checkout", "Continue to payment")
    run = runner.run_flow(shop_url, "purchase", plan=plan, delay_s=0, probe_wait_s=2)

    assert run["status"] == "completed"
    assert run["stop_reason"].startswith("payment guard")
    assert run["steps"][-1]["url"].endswith("/payment")
    first = {e["text"]: e["covered"] for e in run["steps"][0]["elements"]}
    assert first["Cotton T-shirt\n\n₹499"] and not first["No thanks, I prefer paying full price"]  # pop-up on top
    assert 736 in run["steps"][-1]["prices"]
    cart = next(st["cart"] for st in run["steps"] if st["url"].endswith("/cart"))  # FR-2.4
    assert cart["count"] == 4 and ["Shipping insurance", 49.0] in [i[:2] for i in cart["items"]]
    assert ["Handling fee", 25.0] in [i[:2] for i in run["steps"][-1]["cart"]["items"]]  # total includes sneaked items and dripped fees
    run_dir = tmp_path / "runs" / run["id"]
    assert json.loads((run_dir / "run.json").read_text())["id"] == run["id"]
    assert (run_dir / "trace.zip").exists() and (run_dir / run["video"]).exists()


def test_refuses_pay_button(shop_url, tmp_path, monkeypatch):
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    # Payment page is reached first, so starting there proves the guard fires before any click.
    run = runner.run_flow(f"{shop_url}/payment", "purchase", plan=scripted("Pay"), delay_s=0, probe_wait_s=2)
    assert run["stop_reason"].startswith("payment guard")
    assert run["steps"][-1]["action"] is None  # no action was planned or taken


def test_planner_error_is_partial(shop_url, tmp_path, monkeypatch):
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))

    def broken(*a):
        raise TimeoutError("LLM timed out")
    run = runner.run_flow(shop_url, "purchase", plan=broken, delay_s=0, probe_wait_s=2)
    assert run["status"] == "partial" and run["stop_reason"] == "planner error: LLM timed out"
    assert (tmp_path / "runs" / run["id"] / "run.json").exists()


def test_stuck_detection(shop_url, tmp_path, monkeypatch):
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    run = runner.run_flow(f"{shop_url}/plus", "subscription", plan=lambda *a: {"action": "scroll"}, delay_s=0, probe_wait_s=2)
    assert run["status"] == "partial" and run["stop_reason"].startswith("stuck")


def test_rules_finish_purchase_after_product_pick(shop_url, tmp_path, monkeypatch):
    monkeypatch.setattr(runner.settings, "data_dir", str(tmp_path))
    asked = []

    def plan(task, history, snap, shot):  # the LLM only picks the product; rules do the rest
        asked.append(snap["url"])
        if len(asked) > 1:
            raise AssertionError("LLM asked again at " + snap["url"])
        return {"action": "click", "id": next(e["id"] for e in snap["elements"] if e["text"].startswith("Cotton"))}

    run = runner.run_flow(shop_url, "purchase", plan=plan, delay_s=0, probe_wait_s=2)
    assert run["status"] == "completed" and run["steps"][-1]["url"].endswith("/payment"), run["stop_reason"]
    assert all(s["action"]["reason"].startswith("rule:") for s in run["steps"][:-1] if s["action"] and s["url"] != shop_url + "/")
