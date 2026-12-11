"""Serves the demo shop for tests: shop_url (dark mode) and clean_shop_url (no planted patterns)."""
import importlib.util
import os
import tempfile
import threading
import time
from pathlib import Path

import pytest
import uvicorn

# Before any app import: tests get their own throwaway database.
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

SHOP = Path(__file__).parents[2] / "demo_shop" / "app.py"


def serve(mode: str, port: int):
    # Loaded by path under its own name: the shop's app.py would clash with the backend's app package,
    # and DEMO_MODE is read when the module runs.
    os.environ["DEMO_MODE"] = mode
    spec = importlib.util.spec_from_file_location(f"demo_shop_{mode}", SHOP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    os.environ.pop("DEMO_MODE")
    server = uvicorn.Server(uvicorn.Config(mod.app, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    return server


@pytest.fixture(scope="session")
def shop_url():
    server = serve("dark", 8101)
    yield "http://127.0.0.1:8101"
    server.should_exit = True


@pytest.fixture(scope="session")
def clean_shop_url():
    server = serve("clean", 8102)
    yield "http://127.0.0.1:8102"
    server.should_exit = True
