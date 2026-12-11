import importlib
import json
import re
from collections import Counter
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def shop(monkeypatch, mode):
    monkeypatch.setenv("DEMO_MODE", mode)
    import app
    return TestClient(importlib.reload(app).app)


@pytest.mark.parametrize("mode", ["dark", "clean"])
def test_purchase_flow(monkeypatch, mode):
    c = shop(monkeypatch, mode)
    dark = mode == "dark"
    home = c.get("/").text
    assert ("countdown" in home) == dark
    assert ("Sponsored" in home) == (not dark)  # disguised ad: label only in clean mode
    assert ("Only 2 left" in c.get("/product/1").text) == dark

    c.post("/cart/add", data={"pid": 1, **({"protection": "1"} if dark else {})})  # browser sends the pre-ticked box
    cart = c.get("/cart").text
    assert ("Shipping insurance" in cart) == dark  # basket sneaking
    checkout = c.get("/checkout").text
    assert ("Convenience fee" in checkout) == dark  # drip pricing
    assert ('name="offers" checked' in checkout) == dark  # pre-ticked consent
    assert ("₹711" if dark else "₹499") in checkout  # 499 + 10 + 49 + 99 sneaked + 39 + 15 fees
    assert ("₹736" if dark else "₹499") in c.get("/payment").text  # + 25 handling fee


@pytest.mark.parametrize("mode,steps", [("dark", 4), ("clean", 1)])
def test_cancellation_effort(monkeypatch, mode, steps):
    c = shop(monkeypatch, mode)
    c.post("/plus/subscribe")
    assert "Active" in c.get("/account").text
    for step in range(1, steps + 1):
        c.get(f"/account/cancel?step={step}")
    assert "Not active" in c.get("/account").text


@pytest.mark.parametrize("mode", ["dark", "clean"])
def test_ground_truth_matches_pages(monkeypatch, mode):
    gt = json.loads((Path(__file__).parent / "ground_truth.json").read_text(encoding="utf-8"))["patterns"]
    assert len(gt) >= 27 and all(n >= 3 for n in Counter(p["pattern"] for p in gt).values())
    guest = shop(monkeypatch, mode)
    member = TestClient(guest.app)  # account pages need a Plus member; checkout upsells only to guests
    for c in (guest, member):
        c.post("/cart/add", data={"pid": 1})
    member.post("/plus/subscribe")
    get = lambda page: (member if page.startswith("/account") else guest).get(page).text
    for p in gt:  # each planted element is on the page the file names, in dark mode only
        html = get(p["page"])
        assert (f'data-gt="{p["id"]}"' in html) == (mode == "dark"), (p["id"], mode)
    found = set()
    for page in {p["page"] for p in gt}:
        found |= set(re.findall(r'data-gt="(\w+)"', get(page)))
    assert found == ({p["id"] for p in gt} if mode == "dark" else set())  # no unlisted markers
