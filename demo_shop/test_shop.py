import importlib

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

    c.post("/cart/add", data={"pid": 1})
    cart = c.get("/cart").text
    assert ("Shipping insurance" in cart) == dark  # basket sneaking
    checkout = c.get("/checkout").text
    assert ("Convenience fee" in checkout) == dark  # drip pricing
    assert ("checked>" in checkout) == dark  # pre-ticked consent
    assert ("₹612" if dark else "₹499") in c.get("/payment").text


@pytest.mark.parametrize("mode,steps", [("dark", 4), ("clean", 1)])
def test_cancellation_effort(monkeypatch, mode, steps):
    c = shop(monkeypatch, mode)
    c.post("/plus/subscribe")
    assert "Active" in c.get("/account").text
    for step in range(1, steps + 1):
        c.get(f"/account/cancel?step={step}")
    assert "Not active" in c.get("/account").text
