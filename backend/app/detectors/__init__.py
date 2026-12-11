"""Dark-pattern detectors (FR-3, FR-4). Each one implements Detector.run(runs) -> list of findings.

A run is the record run_flow writes (run.json). A finding is a dict with: ccpa_category, detector,
confidence (low/medium/high), flow, run_id, step_index, url, bbox, explanation, evidence, subject.
"""
from urllib.parse import urlsplit

CATEGORIES = ["false_urgency", "basket_sneaking", "drip_pricing", "subscription_trap", "confirm_shaming",
              "interface_interference", "trick_question", "disguised_ads", "nagging"]


def page_path(url: str) -> str:
    u = urlsplit(url)
    return u.path + (f"?{u.query}" if u.query else "")


def page_key(url: str) -> str:
    """The page without its query: /?deleted=1 is still the home page."""
    return urlsplit(url).path


class Detector:
    name = ""
    kind = "static"  # or "dynamic"

    def __init__(self, llm=None):
        self.llm = llm  # None: rules only

    def run(self, runs: list[dict]) -> list[dict]:
        raise NotImplementedError

    def finding(self, category: str, run: dict, step: dict | None, explanation: str, subject: str,
                bbox=None, confidence: str = "high", evidence: list[str] | None = None) -> dict:
        return {"ccpa_category": category, "detector": self.name, "confidence": confidence,
                "flow": run["flow"], "run_id": run["id"], "step_index": step["index"] if step else None,
                "url": step["url"] if step else run["url"], "bbox": bbox, "explanation": explanation,
                "evidence": evidence or ([step["screenshot"]] if step else []), "subject": subject}


def all_detectors(llm=None) -> list[Detector]:
    from app.detectors.dynamic import BasketSneaking, DripPricing, FalseUrgency, Nagging, SubscriptionTrap
    from app.detectors.static import ConfirmShaming, DisguisedAds, InterfaceInterference, TrickQuestion
    return [cls(llm) for cls in (ConfirmShaming, InterfaceInterference, TrickQuestion, DisguisedAds,
                                 FalseUrgency, BasketSneaking, DripPricing, SubscriptionTrap, Nagging)]


def run_all(runs: list[dict], llm=None, dynamic: bool = True) -> list[dict]:
    """Run every detector and keep the first finding per (category, subject): a pop-up seen on ten
    pages is one finding. dynamic=False gives the static-only baseline (RQ3)."""
    seen, out = set(), []
    for det in all_detectors(llm):
        if det.kind == "dynamic" and not dynamic:
            continue
        for f in det.run(runs):
            key = (f["ccpa_category"], f["subject"])
            if key not in seen:
                seen.add(key)
                out.append(f)
    return out
