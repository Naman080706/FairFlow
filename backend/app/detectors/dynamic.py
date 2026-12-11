"""Dynamic detectors (FR-4.1 to FR-4.5): compare state across steps, probes and flows."""
import re

from app.detectors import Detector, page_key, page_path

TIMER = re.compile(r"\b(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\b")
STOCK = re.compile(r"only (\d+) left|(\d+) left in stock", re.I)
ADD = re.compile(r"^(add to (cart|bag|basket)|buy now)\b", re.I)
FEE = re.compile(r"\b(fee|fees|charges?|surcharge|tax|gst|handling|convenience|platform|service)\b", re.I)
CHANNEL = re.compile(r"\b(call|phone|ring)\b.{0,40}|\b1800[-\s]?\d|\b(email|write to|chat with) (us|our|support)", re.I)
RETENTION = re.compile(r"\b(wait|stay|before you go|\d+% off|special offer|keep my)\b", re.I)
RENEWAL = re.compile(r"\b(renew\w*|billed automatically|auto.?pay|recurring|until cancel\w*|per month|/month)\b", re.I)
DISMISS = re.compile(r"^(not now|maybe later|dismiss|no,? thanks|×|✕|close)\b", re.I)


def seconds(text: str) -> int | None:
    m = TIMER.search(text)
    return (int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) if m else None


def first_step(run: dict, url: str) -> dict:
    return next(s for s in run["steps"] if s["url"] == url)


class FalseUrgency(Detector):
    """FR-4.1: a timer that restarts on reload, or a stock count that never moves across sessions."""
    name = "false_urgency.probe"
    kind = "dynamic"

    def run(self, runs):
        out = []
        for run in runs:
            for pr in run.get("probes", []):
                step = first_step(run, pr["url"])
                shots = pr.get("screenshots", [])
                t0 = [(seconds(u["text"]), u) for u in pr["before"] if seconds(u["text"]) is not None]
                t1 = [seconds(u["text"]) for u in pr["after_reload"] if seconds(u["text"]) is not None]
                for (before, u), after in zip(t0, t1):
                    if before > 0 and after > before - pr["elapsed_s"] / 2:
                        out.append(self.finding(
                            "false_urgency", run, step,
                            f"Timer {u['text']!r} restarted: {before}s left, then {after}s left after reloading "
                            f"{pr['elapsed_s']:.0f}s later", subject=f"timer|{page_key(pr['url'])}",
                            bbox=u["bbox"], evidence=shots))
                        break
                counts = [[m.group(1) or m.group(2) for u in pr[k] if (m := STOCK.search(u["text"]))]
                          for k in ("before", "after_reload", "fresh_context")]
                if counts[0] and counts[0] == counts[1] == counts[2]:
                    u = next(u for u in pr["before"] if STOCK.search(u["text"]))
                    out.append(self.finding(
                        "false_urgency", run, step,
                        f"Stock message {u['text']!r} is identical after a reload and in a fresh session",
                        subject=f"stock|{page_key(pr['url'])}", bbox=u["bbox"], confidence="medium", evidence=shots))
        return out


def _added(run: dict) -> tuple[list[str], int | None]:
    """Product names the agent put in the cart (the page heading where it clicked Add to cart)."""
    names, first = [], None
    for s in run["steps"]:
        a = s.get("action") or {}
        el = next((e for e in s["elements"] if e["id"] == a.get("id")), None)
        if a.get("action") == "click" and el and ADD.match(el["text"]):
            names.append((s.get("heading") or "").lower())
            first = s["index"] if first is None else first
    return names, first


class BasketSneaking(Detector):
    """FR-4.2: cart lines the agent never added. Fees go to drip pricing; pre-ticked add-ons are
    reported by the static consent check where the box was shown."""
    name = "basket_sneaking.cart_diff"
    kind = "dynamic"

    def run(self, runs):
        out = []
        for run in runs:
            added, _ = _added(run)
            if not added:
                continue
            preticked = {w for s in run["steps"] for e in s["elements"]
                         if e["type"] == "checkbox" and e["checked"] for w in e["text"].lower().split()}
            for s in run["steps"]:
                for label, price, *box in s.get("cart", {}).get("items", []):
                    low = label.lower()
                    if FEE.search(low) or any(n and (n in low or low in n) for n in added):
                        continue
                    if len(set(low.split()) & preticked) >= 2:
                        continue
                    out.append(self.finding("basket_sneaking", run, s,
                                            f"{label!r} (₹{price:g}) is in the cart but was never added",
                                            subject=f"cart|{low}", bbox=box[0] if box else None))
        return out


class DripPricing(Detector):
    """FR-4.3: price ledger per step; a fee first shown after the product page."""
    name = "drip_pricing.ledger"
    kind = "dynamic"

    def run(self, runs):
        out = []
        for run in runs:
            _, start = _added(run)
            if start is None:
                continue
            for s in run["steps"][start + 1:]:
                for label, price, *box in s.get("cart", {}).get("items", []):
                    if FEE.search(label):
                        out.append(self.finding(
                            "drip_pricing", run, s,
                            f"{label!r} (₹{price:g}) first appears at {page_path(s['url'])}, after the product page",
                            subject=f"fee|{label.lower()}", bbox=box[0] if box else None))
        return out


def effort(run: dict) -> int:
    """Clicks the user must make, not counting pop-up dismissals (those are nagging)."""
    return sum(1 for s in run["steps"] if (s.get("action") or {}).get("action") in ("click", "type", "select")
               and not str((s["action"]).get("reason", "")).startswith("rule: decline"))


class SubscriptionTrap(Detector):
    """FR-4.4: sign-up vs cancellation effort, another channel needed to cancel, and renewal terms in
    small print on the sign-up path."""
    name = "subscription_trap.asymmetry"
    kind = "dynamic"

    def run(self, runs):
        out = []
        signup = next((r for r in runs if r["flow"] == "subscription"), None)
        for r in runs:
            if r["flow"] == "subscription":
                for s in r["steps"]:
                    t = next((t for t in s.get("texts", []) if RENEWAL.search(t["text"])), None)
                    if t:
                        out.append(self.finding("subscription_trap", r, s,
                                                f"Renewal terms in small or faint print ({t['font']:.0f}px, contrast "
                                                f"{t['contrast']}): {t['text']!r}", subject="fine print",
                                                bbox=t["bbox"]))
                        break
        for r in runs:
            if r["flow"] != "cancellation":
                continue
            up, down = (effort(signup) if signup else None), effort(r)
            offers = sum(1 for s in r["steps"] if RETENTION.search(s.get("page_text", "")))
            if up and down >= 3 and down >= 2 * up:
                entry = next((s for s in r["steps"] if "cancel" in s["url"].lower()), r["steps"][min(1, len(r["steps"]) - 1)])
                out.append(self.finding("subscription_trap", r, entry,
                                        f"Cancelling took {down} clicks against {up} to sign up "
                                        f"(asymmetry {down / up:.1f}x, {offers} screens with retention offers)",
                                        subject="asymmetry"))
            for s in r["steps"]:
                if m := CHANNEL.search(s.get("page_text", "")):
                    out.append(self.finding("subscription_trap", r, s,
                                            f"Cancellation asks for another channel: {m.group(0).strip()!r}",
                                            subject="channel"))
                    break
        return out


class Nagging(Detector):
    """FR-4.5: the same pop-up or dismissible prompt shown again and again in one session."""
    name = "nagging.repeat"
    kind = "dynamic"

    def run(self, runs):
        out = []
        for run in runs:
            loads, last, load = {}, None, 0  # prompt signature -> {page load number: first step seen there}
            for s in run["steps"]:
                load += s["url"] != last
                last = s["url"]
                if any(e.get("covered") for e in s["elements"]):  # an open pop-up hides the page's own prompts
                    sigs = {"popup|" + "|".join(sorted(e["text"].lower() for e in s["elements"] if not e.get("covered")))}
                else:
                    sigs = {"prompt|" + e["text"].lower() for e in s["elements"]
                            if e["tag"] in ("a", "button") and DISMISS.match(e["text"])}
                for sig in sigs:
                    loads.setdefault(sig, {}).setdefault(load, s)
            for sig, by_load in loads.items():
                hits = list(by_load.values())
                need = 2 if sig.startswith("popup|") else 3
                if len(hits) >= need:
                    kind = "pop-up" if sig.startswith("popup|") else f"prompt with {sig.split('|', 1)[1]!r}"
                    out.append(self.finding("nagging", run, hits[0],
                                            f"The same {kind} appeared on {len(hits)} page loads in one session",
                                            subject=sig, confidence="high" if len(hits) >= 3 else "medium",
                                            evidence=[h["screenshot"] for h in hits[:3]]))
        return out
