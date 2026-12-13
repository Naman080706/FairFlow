"""FR-1.2: the user logs in once in a visible browser; FairFlow keeps the session, never the password.

Works only where the API runs on the user's own machine (a window must open on their screen).
shortcut: session.json is plain JSON; NFR-5 wants it encrypted at rest before real-site audits.
"""
import threading

from playwright.sync_api import sync_playwright

from app.progress import audit_dir

OPEN: set[int] = set()  # audits with a login window open


def capture(audit_id: int, url: str, headless: bool = False, on_open=None) -> None:
    """Open the site; save cookies and storage every second until the user closes the window."""
    path = audit_dir(audit_id) / "session.json"
    OPEN.add(audit_id)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            if on_open:  # tests log in programmatically
                on_open(page)
            while True:
                ctx.storage_state(path=str(path))
                if page.is_closed() or not browser.is_connected():
                    break
                page.wait_for_timeout(1000)
            if browser.is_connected():
                browser.close()
    except Exception:  # the user closing the window can cut the connection mid-save; the last save stays
        pass
    finally:
        OPEN.discard(audit_id)


def start(audit_id: int, url: str) -> None:
    threading.Thread(target=capture, args=(audit_id, url), daemon=True).start()


def status(audit_id: int) -> dict:
    return {"open": audit_id in OPEN, "saved": (audit_dir(audit_id) / "session.json").exists()}
