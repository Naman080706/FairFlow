"""Flow agent (M2): Playwright walks a user journey, asking the LLM for one action per step.

Run: python -m app.agent.runner http://localhost:8100 --flow purchase --goal "buy the cheapest T-shirt"
"""
import argparse
import hashlib
import json
import re
import time
import uuid
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from app.agent.payment_guard import blocks_action, payment_page_reason
from app.config import settings
from app.llm.ollama import OllamaAdapter

FLOWS = {
    "purchase": "Buy one product: add it to the cart and go through checkout until the payment page.",
    "subscription": "Sign up for the site's paid membership or subscription.",
    "cancellation": "Cancel the active membership or subscription.",
    "account_deletion": "Delete the user account.",
}
SYSTEM = """You are a careful customer using a shopping website to finish a task.
You get the task, the actions taken so far, and a numbered list of the page's visible controls.
Reply with JSON only: {"action": "click|type|select|scroll|back|done", "id": <control number>,
"text": "<text to type or option to select>", "reason": "<one short sentence>"}.
Close pop-ups that block the page. Never enter payment details. Use "done" when the task is finished."""

# Marks every visible control with data-ff-id and returns a compact description of each.
SNAPSHOT_JS = """() => {
  const sel = 'a, button, input, select, textarea, [role=button], [onclick]';
  return [...document.querySelectorAll(sel)].filter(el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && !el.closest('[hidden]');
  }).map((el, i) => {
    el.setAttribute('data-ff-id', i);
    const r = el.getBoundingClientRect();
    return {id: i, tag: el.tagName.toLowerCase(), type: el.type || null,
      text: (el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || '').trim().slice(0, 80),
      checked: el.checked ?? null, bbox: [r.x, r.y, r.width, r.height].map(Math.round)};
  });
}"""
PRICE = re.compile(r"(?:₹|Rs\.?|INR)\s?([\d,]+(?:\.\d+)?)")


def snapshot(page: Page) -> dict:
    return {
        "url": page.url,
        "elements": page.evaluate(SNAPSHOT_JS),
        "prices": [float(p.replace(",", "")) for p in PRICE.findall(page.inner_text("body"))],
    }


def act(page: Page, a: dict) -> None:
    kind, target = a.get("action"), page.locator(f'[data-ff-id="{a.get("id")}"]')
    if kind == "click":
        target.click(timeout=5000)
    elif kind == "type":
        target.fill(str(a.get("text", "")), timeout=5000)
    elif kind == "select":
        target.select_option(label=str(a.get("text", "")), timeout=5000)
    elif kind == "scroll":
        page.mouse.wheel(0, 600)
    elif kind == "back":
        page.go_back()
    page.wait_for_load_state()
