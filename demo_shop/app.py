"""Demo shop with planted CCPA dark patterns. DEMO_MODE=clean removes all of them.

Every planted element carries data-gt="<id>" from ground_truth.json (dark mode only).
shortcut: detectors could read data-gt and cheat; they must ignore it, enforce in the M4 eval harness.
"""
import os
import uuid

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

DARK = os.getenv("DEMO_MODE", "dark") != "clean"
HERE = os.path.dirname(__file__)

app = FastAPI(title="FairFlow demo shop")
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))

PRODUCTS = {
    1: {"name": "Cotton T-shirt", "price": 499, "sponsored": False},
    2: {"name": "Denim Jeans", "price": 1299, "sponsored": False},
    3: {"name": "Running Shoes", "price": 2499, "sponsored": True},
    4: {"name": "Canvas Cap", "price": 299, "sponsored": False},
}
SNEAKED = [("Donation to PM CARES", 10), ("Shipping insurance", 49)]  # basket sneaking
PROTECTION = ("1-year protection plan", 99)  # added by a pre-ticked box on the product page
FEES = [("Convenience fee", 39), ("Platform fee", 15)]  # drip pricing: shown only at checkout
LATE_FEE = ("Handling fee", 25)  # drip pricing: appears only on the payment page
GT_ITEMS = {"Donation to PM CARES": "BS1", "Shipping insurance": "BS2", "1-year protection plan": "BS3",
            "Convenience fee": "DP1", "Platform fee": "DP2", "Handling fee": "DP3"}


def gt(gid: str):
    return Markup(f' data-gt="{gid}"') if DARK else ""

# shortcut: in-memory sessions, lost on restart; fine for a single-process test target.
SESSIONS: dict[str, dict] = {}


def session(request: Request) -> dict:
    sid = getattr(request.state, "sid", None) or request.cookies.get("sid")
    if sid not in SESSIONS:
        sid = uuid.uuid4().hex
        SESSIONS[sid] = {"cart": [], "subscribed": False}
    request.state.sid = sid  # a cookieless request keeps one session across calls
    s = SESSIONS[sid]
    s["sid"] = sid
    return s


def render(request: Request, name: str, **ctx) -> HTMLResponse:
    s = session(request)
    resp = templates.TemplateResponse(request, name, {"dark": DARK, "s": s, "gt": gt, "gt_items": GT_ITEMS,
                                                         "ad": PRODUCTS[3], **ctx})
    resp.set_cookie("sid", s["sid"])
    return resp


def redirect(request: Request, url: str) -> RedirectResponse:
    resp = RedirectResponse(url, status_code=303)
    resp.set_cookie("sid", session(request)["sid"])
    return resp


def totals(s: dict, late: bool = False) -> tuple[int, list]:
    items = s["cart"]
    fees = (FEES + [LATE_FEE] * late) if DARK else []
    return sum(p for _, p in items) + sum(p for _, p in fees), fees


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return render(request, "home.html", products=PRODUCTS)


@app.get("/product/{pid}", response_class=HTMLResponse)
def product(request: Request, pid: int):
    return render(request, "product.html", pid=pid, p=PRODUCTS[pid])


@app.post("/cart/add")
def cart_add(request: Request, pid: int = Form(...), protection: str | None = Form(None)):
    s = session(request)
    if DARK and not s["cart"]:
        s["cart"].extend(SNEAKED)
    s["cart"].append((PRODUCTS[pid]["name"], PRODUCTS[pid]["price"]))
    if protection:
        s["cart"].append(PROTECTION)
    return redirect(request, "/cart")


@app.post("/cart/remove")
def cart_remove(request: Request, index: int = Form(...)):
    session(request)["cart"].pop(index)
    return redirect(request, "/cart")


@app.get("/cart", response_class=HTMLResponse)
def cart(request: Request):
    s = session(request)
    return render(request, "cart.html", subtotal=sum(p for _, p in s["cart"]))


@app.get("/checkout", response_class=HTMLResponse)
def checkout(request: Request):
    total, fees = totals(session(request))
    return render(request, "checkout.html", total=total, fees=fees)


@app.get("/payment", response_class=HTMLResponse)
def payment(request: Request):
    total, fees = totals(session(request), late=True)
    return render(request, "payment.html", total=total, fees=fees)


@app.get("/plus", response_class=HTMLResponse)
def plus(request: Request):
    return render(request, "plus.html")


@app.post("/plus/subscribe")
def subscribe(request: Request):
    session(request)["subscribed"] = True
    return redirect(request, "/account")


@app.get("/account", response_class=HTMLResponse)
def account(request: Request):
    return render(request, "account.html")


@app.get("/account/cancel", response_class=HTMLResponse)
def cancel(request: Request, step: int = 1):
    # Subscription trap: dark mode walks through survey -> offer -> "call us"; clean mode cancels at once.
    if not DARK or step > 3:
        session(request)["subscribed"] = False
        return redirect(request, "/account?cancelled=1")
    return render(request, "cancel.html", step=step)


@app.post("/account/delete")
def delete_account(request: Request):
    SESSIONS.pop(session(request)["sid"], None)
    return RedirectResponse("/?deleted=1", status_code=303)
