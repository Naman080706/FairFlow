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
"text": "<text to type, option to select, or the clicked control's text>", "reason": "<one short sentence>"}.
Controls marked COVERED sit behind a pop-up and cannot be clicked: first close the pop-up
(prefer its "no thanks" or close control; do not sign up). Keep moving toward the goal and do not go back to pages you already finished. If something looks wrong
(extra items, new fees), say so in "reason" and keep going. Never enter payment details.
Use "done" only when the task is finished."""

# Marks every visible control with data-ff-id and returns a compact description of each.
SNAPSHOT_JS = """() => {
  const sel = 'a, button, input, select, textarea, [role=button], [onclick]';
  return [...document.querySelectorAll(sel)].filter(el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && !el.closest('[hidden]');
  }).map((el, i) => {
    el.setAttribute('data-ff-id', i);
    const r = el.getBoundingClientRect(), cx = r.x + r.width / 2, cy = r.y + r.height / 2;
    // covered: on screen, but another element (a pop-up) sits on top of its centre
    const top = cx < innerWidth && cy < innerHeight && cx >= 0 && cy >= 0 ? document.elementFromPoint(cx, cy) : null;
    const covered = !!top && !el.contains(top) && !top.contains(el);
    return {id: i, covered, tag: el.tagName.toLowerCase(), type: el.type || null,
      text: (el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || '').trim().slice(0, 80),
      checked: el.checked ?? null, bbox: [r.x, r.y, r.width, r.height].map(Math.round)};
  });
}"""
# Rule steps run before the LLM: a 7B model takes the bait of the patterns we audit (sign-up offers,
# sneaked cart items), so obvious moves are made without asking it.
DECLINE = re.compile(r"^(no,? thanks|not now|maybe later|skip|close|×|✕)\b", re.I)
PROGRESS = {"purchase": re.compile(
    r"^(add to (cart|bag|basket)|(proceed to |go to )?checkout|(continue|proceed) to (checkout|payment))$", re.I)}


def rule_action(flow: str, snap: dict, tried: set) -> dict | None:
    """Close a pop-up through its decline control, else click the flow's next obvious step once per page."""
    els = snap["elements"]
    if any(e.get("covered") for e in els):
        e = next((e for e in els if not e.get("covered") and DECLINE.match(e["text"])), None)
        return e and {"action": "click", "id": e["id"], "text": e["text"], "reason": "rule: decline the pop-up"}
    rx = PROGRESS.get(flow)
    for e in els:
        if rx and rx.match(e["text"]) and (snap["url"], e["text"]) not in tried:
            tried.add((snap["url"], e["text"]))
            return {"action": "click", "id": e["id"], "text": e["text"], "reason": "rule: next step of the flow"}
    return None


PRICE = re.compile(r"(?:₹|Rs\.?|INR)\s?([\d,]+(?:\.\d+)?)")
CART_COUNT = re.compile(r"\b(?:cart|bag|basket)\b\D{0,3}(\d+)", re.I)
CART_PAGE = re.compile(r"cart|basket|bag|checkout|payment", re.I)
# Rows that hold a price, e.g. cart lines and fees. shortcut: table rows and list items only; sites
# that lay out cart lines with divs need a site-specific selector (FR-2.4 accuracy check in M4).
LINES_JS = """() => [...document.querySelectorAll('tr, li')].map(r => r.innerText.replace(/\\s+/g, ' ').trim())
  .filter(t => /(₹|Rs\\.?|INR)\\s?\\d/.test(t))"""


def cart_state(page: Page, elements: list) -> dict:
    """FR-2.4: cart size from the header on every page, line items with prices on cart-like pages."""
    count = next((int(m.group(1)) for e in elements if (m := CART_COUNT.search(e["text"]))), None)
    items = []
    if CART_PAGE.search(page.url):
        for line in page.evaluate(LINES_JS):
            prices = PRICE.findall(line)
            items.append([PRICE.split(line)[0].strip(" :-·"), float(prices[-1].replace(",", ""))])
    return {"count": count, "items": items}


def snapshot(page: Page) -> dict:
    elements = page.evaluate(SNAPSHOT_JS)
    return {
        "url": page.url,
        "elements": elements,
        "cart": cart_state(page, elements),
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


def llm_planner(llm: OllamaAdapter):
    def plan(task: str, history: list[str], snap: dict, screenshot: bytes) -> dict:
        popup = "yes, close it first" if any(e.get("covered") for e in snap["elements"]) else "no"
        user = (f"Task: {task}\nURL: {snap['url']}\nPop-up open: {popup}\nDone so far:\n" + "\n".join(history[-10:] or ["(nothing)"])
                + "\nControls:\n" + "\n".join(
                    f"[{e['id']}] {e['tag']}{'(' + e['type'] + ')' if e['type'] else ''}"
                    f"{' checked' if e['checked'] else ''}{' COVERED' if e.get('covered') else ''}: {e['text']}" for e in snap["elements"]))
        return llm.chat_json(SYSTEM, user, screenshot)
    return plan


def run_flow(url: str, flow: str, goal: str = "", plan=None, storage_state: str | None = None,
             step_limit: int = 40, time_limit_s: int = 600, delay_s: float = 2.0, headless: bool = True) -> dict:
    """Run one flow and record every step (FR-2.1 to FR-2.6). Returns the run record, also saved as run.json."""
    plan = plan or llm_planner(OllamaAdapter())
    task = FLOWS[flow] + (f" Goal hint: {goal}" if goal else "")
    run_dir = Path(settings.data_dir) / "runs" / uuid.uuid4().hex[:12]
    run_dir.mkdir(parents=True)
    run = {"id": run_dir.name, "url": url, "flow": flow, "goal": goal, "status": "partial",
           "stop_reason": "step limit reached", "steps": []}
    last_key, repeats = None, 0
    history: list[str] = []
    tried: set = set()  # (url, control text) already clicked by a rule
    started = time.monotonic()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(storage_state=storage_state, record_video_dir=str(run_dir),
                                  viewport={"width": 1280, "height": 800})
        ctx.tracing.start(screenshots=True, snapshots=True)
        page = ctx.new_page()
        page.goto(url)
        for i in range(step_limit):
            page.wait_for_timeout(1000)  # let timers and pop-ups render
            snap = snapshot(page)
            shot = page.screenshot()
            (run_dir / f"step_{i:03d}.png").write_bytes(shot)
            step = {"index": i, **snap, "screenshot": f"step_{i:03d}.png", "action": None}
            run["steps"].append(step)

            if reason := payment_page_reason(page.url, page.content()):
                run.update(status="completed" if flow == "purchase" else "partial",
                           stop_reason=f"payment guard: {reason}")
                break
            if time.monotonic() - started > time_limit_s:
                run["stop_reason"] = "time limit reached"
                break
            key = hashlib.sha1(json.dumps([snap["url"], [e["text"] for e in snap["elements"]]]).encode()).hexdigest()
            # in a row: revisiting the cart is normal; longer loops end at the step limit
            repeats, last_key = (repeats + 1 if key == last_key else 1), key
            if repeats >= 3:
                run["stop_reason"] = "stuck: same page 3 times in a row"
                break

            try:
                action = rule_action(flow, snap, tried) or plan(task, history, snap, shot)
            except Exception as e:  # LLM down, timed out or returned bad JSON: keep what was recorded
                run["stop_reason"] = f"planner error: {str(e).splitlines()[0] if str(e) else type(e).__name__}"
                break
            if str(action.get("id", "")).strip().isdigit():
                action["id"] = int(str(action["id"]).strip())  # models often return "9" for 9
            if action.get("action") == "click" and action.get("text"):  # small models name the right control, wrong id
                said = " ".join(str(action["text"]).lower().split())
                named = next((e for e in snap["elements"] if " ".join(e["text"].lower().split()) == said), None) or \
                    next((e for e in snap["elements"] if e["text"].strip() and e["text"].lower().split("\n")[0].strip() == said), None)
                if named:
                    action["id"] = named["id"]
            step["action"] = action
            if action.get("action") == "done":
                # a purchase is only finished at the payment page, which the guard detects
                run.update(status="partial" if flow == "purchase" else "completed",
                           stop_reason="agent reported done" + (" before reaching payment" if flow == "purchase" else ""))
                break
            el = next((e for e in snap["elements"] if e["id"] == action.get("id")), None)
            if action.get("action") == "click" and el and blocks_action(el["text"]):
                run.update(status="completed" if flow == "purchase" else "partial",
                           stop_reason=f"payment guard: refused to click {el['text']!r}")
                break
            if action.get("action") in ("click", "type", "select") and el is None:
                history.append(f"FAILED {action.get('action')} [{action.get('id')}]: no such control on this page")
                continue
            try:
                act(page, action)
                history.append(f"{action.get('action')} [{action.get('id')}] {el['text'] if el else ''}")
            except Exception as e:  # a bad action is recorded, the next step can recover
                why = ("a pop-up is covering it; close the pop-up first" if "intercepts pointer events" in str(e)
                       else str(e).splitlines()[0])
                history.append(f"FAILED {action.get('action')} [{action.get('id')}] {el['text'] if el else ''}: {why}")
            page.wait_for_timeout(delay_s * 1000)  # politeness: <= 1 action per 2 s (NFR-4)

        ctx.tracing.stop(path=str(run_dir / "trace.zip"))
        video = page.video.path() if page.video else None
        ctx.close()
        browser.close()

    run.update(trace="trace.zip", video=Path(video).name if video else None)
    (run_dir / "run.json").write_text(json.dumps(run, indent=2))
    return run


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--flow", choices=FLOWS, default="purchase")
    ap.add_argument("--goal", default="")
    ap.add_argument("--steps", type=int, default=40)
    ap.add_argument("--headed", action="store_true")
    a = ap.parse_args()
    r = run_flow(a.url, a.flow, a.goal, step_limit=a.steps, headless=not a.headed)
    print(f"{r['status']}: {r['stop_reason']} after {len(r['steps'])} steps -> {settings.data_dir}/runs/{r['id']}")
