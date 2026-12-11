"""Precision and recall of findings against the demo shop's ground truth (M2 exit: precision >= 0.80)."""
from app.detectors import page_path


def score(findings: list[dict], truth: list[dict]) -> dict:
    """Greedy match: a finding hits an unmatched truth entry of the same pattern on the same page, else
    of the same pattern on any page. shortcut: page-level matching, not element-level; upgrade to
    bbox overlap with the truth element when real-site labels (M4) carry boxes."""
    left = list(truth)
    tp = []
    for f in findings:
        same = [t for t in left if t["pattern"] == f["ccpa_category"]]
        hit = next((t for t in same if t["page"] == page_path(f["url"])), None) or (same[0] if same else None)
        if hit:
            left.remove(hit)
            tp.append((f, hit))
    n = len(findings)
    per = {}
    for t in truth:
        p = per.setdefault(t["pattern"], {"truth": 0, "found": 0})
        p["truth"] += 1
        p["found"] += any(h is t for _, h in tp)
    return {"precision": len(tp) / n if n else 1.0, "recall": len(tp) / len(truth) if truth else 1.0,
            "tp": len(tp), "findings": n, "missed": [t["id"] for t in left], "per_pattern": per,
            "false_positives": [f for f in findings if not any(f is x for x, _ in tp)]}
