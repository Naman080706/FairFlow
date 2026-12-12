"""Compliance summary over the 13 CCPA patterns, and the PDF self-audit report (FR-6.1)."""
import base64
from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.config import settings
from app.db import Audit

# (key, CCPA name, flows needed to test it; None = any flow, "stretch"/"out" = no detector yet)
CCPA = [
    ("false_urgency", "False urgency", None),
    ("basket_sneaking", "Basket sneaking", ["purchase"]),
    ("confirm_shaming", "Confirm shaming", None),
    ("forced_action", "Forced action", "stretch"),
    ("subscription_trap", "Subscription trap", ["subscription", "cancellation"]),
    ("interface_interference", "Interface interference", None),
    ("bait_and_switch", "Bait and switch", "stretch"),
    ("drip_pricing", "Drip pricing", ["purchase"]),
    ("disguised_ads", "Disguised advertisement", None),
    ("nagging", "Nagging", None),
    ("trick_question", "Trick question", None),
    ("saas_billing", "SaaS billing", "out"),
    ("rogue_malware", "Rogue malware", "out"),
]


def summary(audit: Audit) -> list[dict]:
    """One card per CCPA pattern: found, not found, or not tested (no detector, or its flows not run)."""
    ran = {r.flow_type for r in audit.flow_runs}
    cards = []
    for key, name, needs in CCPA:
        fs = [f for f in audit.findings if f.ccpa_category == key and f.review_status != "false_positive"]
        tested = (needs is None and bool(ran)) or (isinstance(needs, list) and set(needs) <= ran)
        cards.append({"key": key, "name": name, "status": "found" if fs else "not_found" if tested else "not_tested",
                      "findings": len(fs), "confirmed": sum(f.review_status == "confirmed" for f in fs),
                      "needs_review": sum(f.review_status == "needs_review" for f in fs),
                      "note": {"stretch": "detector planned", "out": "out of scope"}.get(needs, "")
                      if isinstance(needs, str) else ""})
    return cards


def _data_uri(path: Path) -> str | None:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode() if path.exists() else None


def render_pdf(audit: Audit) -> Path:
    """Only Confirmed and Needs-review findings go in, grouped by CCPA category, with the screenshot
    and the flagged area boxed. Chromium (Playwright) prints the HTML.
    shortcut: personal data in screenshots is not blurred yet (NFR-5); do it before real-site audits."""
    from playwright.sync_api import sync_playwright
    runs = Path(settings.data_dir) / "runs"
    groups = []
    for key, name, _ in CCPA:
        items = []
        for f in audit.findings:
            if f.ccpa_category != key or f.review_status == "false_positive":
                continue
            shot = runs / f.step.flow_run.run_key / f.step.screenshot_path if f.step else None
            items.append({"f": f, "img": shot and _data_uri(shot), "flow": f.step.flow_run.flow_type if f.step else ""})
        if items:
            groups.append({"name": name, "entries": items})
    env = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=select_autoescape())
    html = env.get_template("report.html").render(
        audit=audit, cards=summary(audit), groups=groups, now=datetime.now(timezone.utc))
    out = Path(settings.data_dir) / "audits" / str(audit.id)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(path=str(out / "report.pdf"), format="A4", print_background=True,
                 margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
        browser.close()
    return out / "report.pdf"
