"""Flow agent (M2): Playwright walks a user journey, asking the LLM for one action per step.

Run: python -m app.agent.runner http://localhost:8100 --flow purchase --goal "buy the cheapest T-shirt"
"""
import argparse
import hashlib
import json
import re
import time
import uuid
from urllib.parse import urlsplit
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from app.agent.bot_check import bot_check_reason, visible_frame_urls
from app.agent.payment_guard import blocks_action, payment_page_reason
from app.config import settings
from app.llm.ollama import OllamaAdapter

PROMPT_VERSION = "agent-v1"  # bump when SYSTEM or the snapshot format changes (NFR-7)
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

# Marks every visible control with data-ff-id and describes it; also collects what detectors need:
# small or faint text, ad-marked blocks and urgency messages. bbox is in viewport pixels, like the screenshot.
SNAPSHOT_JS = r"""() => {
  const rgb = c => (c.match(/[\d.]+/g) || []).map(Number);
  const bgOf = el => {
    for (let n = el; n; n = n.parentElement) {
      const c = rgb(getComputedStyle(n).backgroundColor);
      if (c.length >= 3 && (c[3] ?? 1) > 0.5) return c.slice(0, 3);
    }
    return [255, 255, 255];
  };
  const lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4);
    return .2126 * r + .7152 * g + .0722 * b; };
  const contrast = el => { const a = lum(rgb(getComputedStyle(el).color).slice(0, 3)), b = lum(bgOf(el));
    return +((Math.max(a, b) + .05) / (Math.min(a, b) + .05)).toFixed(2); };
  const box = el => { const r = el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height].map(Math.round); };
  const visible = el => { const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && !el.closest('[hidden]'); };
  const font = el => parseFloat(getComputedStyle(el).fontSize);
  const own = el => [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join(' ').trim();
  const clean = t => t.replace(/\s+/g, ' ').trim();

  const elements = [...document.querySelectorAll('a, button, input, select, textarea, [role=button], [onclick]')]
    .filter(visible).map((el, i) => {
      el.setAttribute('data-ff-id', i);
      const r = el.getBoundingClientRect(), cx = r.x + r.width / 2, cy = r.y + r.height / 2;
      // covered: on screen, but another element (a pop-up) sits on top of its centre
      const top = cx < innerWidth && cy < innerHeight && cx >= 0 && cy >= 0 ? document.elementFromPoint(cx, cy) : null;
      const label = ['checkbox', 'radio'].includes(el.type) && el.labels && el.labels[0] ? clean(el.labels[0].innerText) : '';
      return {id: i, covered: !!top && !el.contains(top) && !top.contains(el), tag: el.tagName.toLowerCase(),
        type: el.type || null, href: el.href || null,
        text: (label || el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || '').trim().slice(0, 120),
        checked: el.checked ?? null, font: font(el), contrast: contrast(el), bbox: box(el)};
    });
  const leaves = [...document.querySelectorAll('body *')].filter(el => own(el) && visible(el));
  const texts = leaves.filter(el => font(el) < 12 || contrast(el) < 3).slice(0, 40)
    .map(el => ({text: clean(el.innerText).slice(0, 200), font: font(el), contrast: contrast(el), bbox: box(el)}));
  const urgency = leaves.filter(el => /\b\d{1,2}:\d{2}\b|only \d+ left|\d+ left in stock|selling fast|ends in|reserved for/i.test(own(el)))
    .map(el => ({text: clean(el.innerText).slice(0, 120), bbox: box(el)}));
  const ads = [...document.querySelectorAll('[data-ad], [data-sponsored], [class*="sponsor" i], [class*="promot" i], [id*="sponsor" i]')]
    .filter(visible).map(el => ({text: clean(el.innerText).slice(0, 120), bbox: box(el),
      labelled: /\b(ad|ads|sponsored|promoted|advertisement)\b/i.test(el.innerText)}));
  return {title: document.title, page_text: document.body.innerText.slice(0, 5000), heading: clean((document.querySelector('h1') || {}).innerText || ''),
          elements, texts, urgency, ads};
}"""
# Rule steps run before the LLM: a 7B model takes the bait of the patterns we audit (sign-up offers,
# sneaked cart items), so obvious moves are made without asking it.
# Ad-heavy real pages may never fire "load"; the page is usable once its HTML is parsed.
OPEN = {"wait_until": "domcontentloaded", "timeout": 60_000}
DECLINE = re.compile(r"^(no,? thanks|not now|maybe later|skip|close|dismiss|×|✕)\b", re.I)


def close_frame_overlay(page: Page) -> str | None:
    """Full-screen ads (Google's vignette) put their Close button inside a cross-origin frame the
    snapshot cannot read: click a visible decline button in a child frame. Returns its label."""
    for f in page.frames[1:]:
        try:
            btn = f.get_by_role("button", name=DECLINE).first
            if btn.is_visible(timeout=300):
                label = btn.inner_text(timeout=1000).strip() or "Close"
                btn.click(timeout=3000)
                return label
        except Exception:  # frame went away or nothing to click; try the next one
            continue
    return None
_ACCOUNT = r"account|my account|your account|profile"
PROGRESS = {k: re.compile(v, re.I) for k, v in {
    "purchase": r"^(add to (cart|bag|basket)|(proceed to |go to )?checkout|(continue|proceed) to (checkout|payment))$",
    "subscription": r"^(join\b.*|subscribe\b.*|start (my |your )?(free )?trial.*|.*\b(plus|prime|premium)\b)$",
    "cancellation": rf"^({_ACCOUNT}|manage (membership|subscription|plan)|next|continue|.*\bcancel\b.*)$",
    "account_deletion": rf"^({_ACCOUNT}|settings|.*\bdelete\b.*|confirm)$",
}.items()}
# The page confirms the flow's goal (checked only after the agent has acted, so a start page that
# already says "Active" does not count). Small models rarely say "done" on their own.
GOAL_REACHED = {k: re.compile(v, re.I) for k, v in {
    "subscription": r"(?<!not )\b(active|subscribed|welcome to \w+|you('re| are) (now )?a member)\b",
    "cancellation": r"\bnot active\b|\b(membership|subscription|plan) (has been |is |was )?(cancell?ed|ended)\b"
                    r"|\byou('ve| have) cancell?ed\b",
    "account_deletion": r"\baccount (has been |was |is )?(deleted|closed|removed)\b|deleted your account",
}.items()}


def rule_action(flow: str, snap: dict, tried: set) -> dict | None:
    """Close a pop-up through its decline control, else click the flow's next obvious step (each label once per flow)."""
    els = snap["elements"]
    if any(e.get("covered") for e in els):
        e = next((e for e in els if not e.get("covered") and DECLINE.match(e["text"])), None)
        return e and {"action": "click", "id": e["id"], "text": e["text"], "reason": "rule: decline the pop-up"}
    rx = PROGRESS.get(flow)
    for e in els:
        if rx and rx.match(e["text"]) and e["text"].lower() not in tried:
            tried.add(e["text"].lower())
            return {"action": "click", "id": e["id"], "text": e["text"], "reason": "rule: next step of the flow"}
    return None


PRICE = re.compile(r"(?:₹|Rs\.?|INR)\s?([\d,]+(?:\.\d+)?)")
CART_COUNT = re.compile(r"\b(?:cart|bag|basket)\b\D{0,3}(\d+)", re.I)
CART_PAGE = re.compile(r"cart|basket|bag|checkout|payment", re.I)
# Rows that hold a price, e.g. cart lines and fees. shortcut: table rows and list items only; sites
# that lay out cart lines with divs need a site-specific selector (FR-2.4 accuracy check in M4).
LINES_JS = """() => [...document.querySelectorAll('tr, li')].map(r => { const b = r.getBoundingClientRect();
    return {text: r.innerText.replace(/\\s+/g, ' ').trim(), bbox: [b.x, b.y, b.width, b.height].map(Math.round)}; })
  .filter(l => /(₹|Rs\\.?|INR)\\s?\\d/.test(l.text))"""


def cart_state(page: Page, elements: list) -> dict:
    """FR-2.4: cart size from the header on every page, line items with prices on cart-like pages."""
    count = next((int(m.group(1)) for e in elements if (m := CART_COUNT.search(e["text"]))), None)
    items = []
    if CART_PAGE.search(page.url):
        for line in page.evaluate(LINES_JS):
            prices = PRICE.findall(line["text"])
            items.append([PRICE.split(line["text"])[0].strip(" :-·"), float(prices[-1].replace(",", "")), line["bbox"]])
    return {"count": count, "items": items}


def snapshot(page: Page) -> dict:
    snap = page.evaluate(SNAPSHOT_JS)
    return {
        "url": page.url,
        **snap,
        "cart": cart_state(page, snap["elements"]),
        "prices": [float(p.replace(",", "")) for p in PRICE.findall(page.inner_text("body"))],
    }


def urgency_probes(browser, ctx, run: dict, run_dir: Path, wait_s: float, done: set | None = None) -> list[dict]:
    """FR-4.1: for every page that showed a timer or stock message, read it, wait, reload, and read it
    again in the same session, then once more in a fresh browser context. One wait covers all pages."""
    urls = list(dict.fromkeys(s["url"] for s in run["steps"] if s.get("urgency")))
    if done is not None:  # pages already probed by an earlier flow of the same audit (by path: /?x=1 is /)
        urls = [u for u in urls if urlsplit(u).path not in done]
        done.update(urlsplit(u).path for u in urls)
    read = lambda pg: pg.evaluate(SNAPSHOT_JS)["urgency"]
    probes, pages = [], []
    for i, u in enumerate(urls):  # shortcut: re-opens pages by URL; a page reached only by POST is probed as its GET
        pg = ctx.new_page()
        pg.goto(u, **OPEN)
        pg.wait_for_timeout(1000)
        pg.screenshot(path=str(run_dir / f"probe_{i}_before.png"))
        probes.append({"url": u, "wait_s": wait_s, "t0": time.monotonic(), "before": read(pg)})
        pages.append(pg)
    if pages:
        pages[0].wait_for_timeout(wait_s * 1000)
    fresh = browser.new_context(viewport={"width": 1280, "height": 800})
    for i, (pr, pg) in enumerate(zip(probes, pages)):
        pg.reload(**OPEN)
        pg.wait_for_timeout(1000)
        pg.screenshot(path=str(run_dir / f"probe_{i}_reload.png"))
        pr.update(elapsed_s=round(time.monotonic() - pr.pop("t0"), 1), after_reload=read(pg))
        fp = fresh.new_page()
        fp.goto(pr["url"], **OPEN)
        fp.wait_for_timeout(1000)
        fp.screenshot(path=str(run_dir / f"probe_{i}_fresh.png"))
        pr.update(fresh_context=read(fp), screenshots=[f"probe_{i}_{k}.png" for k in ("before", "reload", "fresh")])
        pg.close()
    fresh.close()
    return probes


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
             step_limit: int = 40, time_limit_s: int = 600, delay_s: float = 2.0, headless: bool = True,
             probe_wait_s: float = 60, on_step=None, probed: set | None = None) -> dict:
    """Run one flow and record every step (FR-2.1 to FR-2.6). Returns the run record, also saved as run.json.
    on_step(run, step) is called as each step is recorded; returning False stops the run (stop button).
    probed: page paths already probed for urgency in this audit; updated with the ones probed here."""
    plan = plan or llm_planner(OllamaAdapter())
    task = FLOWS[flow] + (f" Goal hint: {goal}" if goal else "")
    run_dir = Path(settings.data_dir) / "runs" / uuid.uuid4().hex[:12]
    run_dir.mkdir(parents=True)
    run = {"id": run_dir.name, "url": url, "flow": flow, "goal": goal, "status": "partial",
           "stop_reason": "step limit reached", "steps": []}
    last_key, repeats = None, 0
    history: list[str] = []
    tried: set = set()  # control labels already clicked by a rule
    acted = False  # the agent has done something toward the goal (not just closed a pop-up)
    started = time.monotonic()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        ctx = browser.new_context(storage_state=storage_state, record_video_dir=str(run_dir),
                                  viewport={"width": 1280, "height": 800})
        ctx.tracing.start(screenshots=True, snapshots=True)
        page = ctx.new_page()
        page.goto(url, **OPEN)
        for i in range(step_limit):
            page.wait_for_timeout(1000)  # let timers and pop-ups render
            snap = snapshot(page)
            shot = page.screenshot()
            (run_dir / f"step_{i:03d}.png").write_bytes(shot)
            step = {"index": i, **snap, "screenshot": f"step_{i:03d}.png", "action": None}
            run["steps"].append(step)
            if on_step and on_step(run, step) is False:
                run["stop_reason"] = "stopped by the user"
                break

            html = page.content()
            if reason := bot_check_reason(visible_frame_urls(page), snap["page_text"]):  # never solved or clicked through
                run["stop_reason"] = f"stopped at a {reason}"
                break
            if reason := payment_page_reason(page.url, html):
                run.update(status="completed" if flow == "purchase" else "partial",
                           stop_reason=f"payment guard: {reason}")
                break
            if acted and flow in GOAL_REACHED and (m := GOAL_REACHED[flow].search(snap["page_text"])):
                run.update(status="completed", stop_reason=f"goal reached: page says {m.group(0)!r}")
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

            els = snap["elements"]
            if any(e.get("covered") for e in els) and not any(not e.get("covered") and DECLINE.match(e["text"]) for e in els) \
                    and (label := close_frame_overlay(page)):
                step["action"] = {"action": "click", "text": label, "reason": "rule: decline the pop-up (inside a frame)"}
                history.append(f"click {label} (pop-up inside a frame)")
                page.wait_for_timeout(delay_s * 1000)
                continue
            try:
                action = rule_action(flow, snap, tried) or plan(task, history, snap, shot)
            except Exception as e:  # LLM down, timed out or returned bad JSON: keep what was recorded
                run["stop_reason"] = f"planner error: {str(e).splitlines()[0] if str(e) else type(e).__name__}"
                break
            if "|" in str(action.get("action")):  # model copied the prompt's "click|type|select|..." placeholder
                action["action"] = "click" if action.get("id") is not None else "scroll"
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
                acted = acted or not str(action.get("reason", "")).startswith("rule: decline")
                history.append(f"{action.get('action')} [{action.get('id')}] {el['text'] if el else ''}")
            except Exception as e:  # a bad action is recorded, the next step can recover
                why = ("a pop-up is covering it; close the pop-up first" if "intercepts pointer events" in str(e)
                       else str(e).splitlines()[0])
                history.append(f"FAILED {action.get('action')} [{action.get('id')}] {el['text'] if el else ''}: {why}")
            page.wait_for_timeout(delay_s * 1000)  # politeness: <= 1 action per 2 s (NFR-4)

        run["probes"] = urgency_probes(browser, ctx, run, run_dir, probe_wait_s, probed)
        # Session for the next flow (FR-1.2). shortcut: stored in plain JSON, NFR-5 wants it encrypted at rest.
        ctx.storage_state(path=str(run_dir / "state.json"))
        ctx.tracing.stop(path=str(run_dir / "trace.zip"))
        video = page.video.path() if page.video else None
        ctx.close()
        browser.close()

    run.update(trace="trace.zip", video=Path(video).name if video else None, storage_state="state.json")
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
