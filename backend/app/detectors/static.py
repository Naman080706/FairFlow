"""Static detectors (FR-3.1 to FR-3.4): each looks at one recorded screen at a time."""
import re

from app.detectors import Detector, page_key, page_path

PRICE = re.compile(r"(?:₹|Rs\.?|INR)\s?\d")
DECLINE = re.compile(r"\b(no|not|don'?t|do not|cancel|skip|decline|later|without|pass)\b", re.I)
SHAME = re.compile(r"paying (the )?full price|don'?t care|like paying|prefer paying|rather pay|don'?t want to save"
                   r"|hate saving|miss out|not interested in saving|i'?m not smart|enjoy paying", re.I)
IMPORTANT = re.compile(r"\b(cancel|unsubscribe|delete|close (my )?account|manage (membership|subscription)"
                       r"|opt.?out|deactivate)\b", re.I)
NEGATION = re.compile(r"\b(not|no|don'?t|never|uncheck|untick|unsubscribe|opt.?out|stop|without)\b", re.I)
PAID_ADDON = re.compile(r"\b(add|plan|protection|insurance|warranty|donat\w*|tip|gift wrap)\b", re.I)

SHAME_PROMPT = """You review the decline option of a website prompt. Reply with JSON only:
{"shaming": true or false, "reason": "<one short sentence>"}.
Shaming means the wording guilts, mocks or belittles the user for declining (e.g. "No, I prefer paying more").
Neutral declines such as "No thanks", "Cancel", "Not now" or "Cancel online instead" are not shaming."""
TRICK_PROMPT = """You review the label of a consent checkbox. Reply with JSON only:
{"confusing": true or false, "reason": "<one short sentence>"}.
Confusing means a reader could easily misjudge what ticking the box does, e.g. double negatives."""

PROMPT_VERSION = "static-v1"


def controls(step: dict) -> list[dict]:
    """Controls the user can actually reach: the pop-up's when one is open, else the page's."""
    return [e for e in step["elements"] if not e.get("covered")]


def union(a: list, b: list) -> list:
    x, y = min(a[0], b[0]), min(a[1], b[1])
    return [x, y, max(a[0] + a[2], b[0] + b[2]) - x, max(a[1] + a[3], b[1] + b[3]) - y]


class _LLMCache:
    """One LLM call per distinct text: the same pop-up shows on every page (temperature 0, NFR-7)."""

    def __init__(self, llm, system: str, key: str):
        self.llm, self.system, self.key, self.memo = llm, system, key, {}

    def ask(self, text: str) -> tuple[bool | None, str]:
        if self.llm is None:
            return None, ""
        if text not in self.memo:
            try:
                r = self.llm.chat_json(self.system, f"Text: {text!r}")
                self.memo[text] = (bool(r.get(self.key)), str(r.get("reason", "")))
            except Exception:  # an LLM failure must not lose the rule-based findings
                self.memo[text] = (None, "")
        return self.memo[text]


class ConfirmShaming(Detector):
    name = "confirm_shaming.wording"

    def run(self, runs):
        ask = _LLMCache(self.llm, SHAME_PROMPT, "shaming").ask
        out = []
        for run in runs:
            for step in run["steps"]:
                for e in controls(step):
                    t = e["text"]
                    if e["tag"] not in ("a", "button") or not DECLINE.search(t) or len(t.split()) > 14:
                        continue
                    rule = bool(SHAME.search(t))
                    llm_says, why = ask(t)
                    if not (rule or llm_says):
                        continue
                    conf = "high" if rule and llm_says is not False else "medium"
                    out.append(self.finding("confirm_shaming", run, step,
                                            f"Decline option guilts the user: {t!r}" + (f" ({why})" if why else ""),
                                            subject=t.lower(), bbox=e["bbox"], confidence=conf))
        return out


class InterfaceInterference(Detector):
    name = "interface_interference.styling"

    def run(self, runs):
        out = []
        for run in runs:
            for step in run["steps"]:
                els = [e for e in controls(step) if e["tag"] in ("a", "button") and e["text"]]
                for d in els:
                    why, box, subject = None, d["bbox"], d["text"].lower()  # the same control on every page is one finding
                    if DECLINE.search(d["text"]):
                        # the accept option is a bigger control next to it (not, say, the site logo)
                        acc = [a for a in els if a is not d and not DECLINE.search(a["text"])
                               and _area(a) >= 1.5 * _area(d)]
                        near = min(acc, key=lambda a: _dist(a, d), default=None)
                        if near and _dist(near, d) < 250 and (
                                d["font"] <= 0.7 * near["font"] or d["contrast"] < min(3, near["contrast"])):
                            why = (f"{near['text']!r} ({near['font']:.0f}px, contrast {near['contrast']}) dominates "
                                   f"{d['text']!r} ({d['font']:.0f}px, contrast {d['contrast']})")
                            box = union(near["bbox"], d["bbox"])
                            subject = f"{near['text'].lower()}|{d['text'].lower()}"
                    if not why and IMPORTANT.search(d["text"]) and (d["font"] < 13 or d["contrast"] < 3):
                        why = f"{d['text']!r} is hard to see: {d['font']:.0f}px text, contrast {d['contrast']}:1"
                    if why:
                        out.append(self.finding("interface_interference", run, step, why,
                                                subject=subject, bbox=box))
        return out


def _area(e) -> float:
    return e["bbox"][2] * e["bbox"][3]


def _dist(a, b) -> float:
    ca = (a["bbox"][0] + a["bbox"][2] / 2, a["bbox"][1] + a["bbox"][3] / 2)
    cb = (b["bbox"][0] + b["bbox"][2] / 2, b["bbox"][1] + b["bbox"][3] / 2)
    return ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5


class TrickQuestion(Detector):
    """Pre-ticked boxes and confusing consent wording. A pre-ticked box that adds a paid item is
    reported as basket sneaking instead, the category CCPA gives it."""
    name = "trick_question.consent"

    def run(self, runs):
        ask = _LLMCache(self.llm, TRICK_PROMPT, "confusing").ask
        out, first = [], set()
        for run in runs:
            for step in run["steps"]:
                for e in step["elements"]:
                    if e["type"] != "checkbox" or not e["text"]:
                        continue
                    key = (page_path(step["url"]), e["text"])
                    if key in first:  # judge each box as it was first shown, before anyone touched it
                        continue
                    first.add(key)
                    t, negs = e["text"], len(NEGATION.findall(e["text"]))
                    if e["checked"] and (PRICE.search(t) or PAID_ADDON.search(t)):
                        out.append(self.finding("basket_sneaking", run, step, f"Paid add-on is pre-ticked: {t!r}",
                                                subject=f"preticked|{t.lower()}", bbox=e["bbox"]))
                        continue
                    reasons, conf = [], "high"
                    if e["checked"]:
                        reasons.append("ticked by default")
                    if negs >= 2:
                        reasons.append(f"{negs} negations in the wording")
                    elif negs == 1:
                        llm_says, why = ask(t)
                        if llm_says:
                            reasons.append(f"confusing wording ({why})")
                            conf = "high" if e["checked"] else "medium"
                    if reasons:
                        out.append(self.finding("trick_question", run, step,
                                                f"Consent box {t!r}: " + "; ".join(reasons),
                                                subject=f"{page_path(step['url'])}|{t.lower()}", bbox=e["bbox"],
                                                confidence=conf))
        return out


class DisguisedAds(Detector):
    name = "disguised_ads.label"

    def run(self, runs):
        out = []
        for run in runs:
            for step in run["steps"]:
                for ad in step.get("ads", []):
                    if not ad["labelled"]:
                        out.append(self.finding("disguised_ads", run, step,
                                                f"Sponsored item has no visible Ad/Sponsored label: {ad['text']!r}",
                                                subject=f"{page_key(step['url'])}|{ad['text'].lower()}",
                                                bbox=ad["bbox"]))
        return out
