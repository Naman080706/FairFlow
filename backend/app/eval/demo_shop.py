"""M2 exit check: run all four flows on the dark and clean demo shops with the real LLM, score findings.

Run: python -m app.eval.demo_shop http://localhost:8100 http://localhost:8103 [--rules-only]
"""
import argparse
import json
from pathlib import Path

from app.audit import run_flows
from app.detectors import run_all
from app.eval.scoring import score
from app.llm.ollama import OllamaAdapter

TRUTH = Path(__file__).parents[3] / "demo_shop" / "ground_truth.json"
FLOWS = ["purchase", "subscription", "cancellation", "account_deletion"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dark_url")
    ap.add_argument("clean_url")
    ap.add_argument("--rules-only", action="store_true", help="detectors without the LLM")
    ap.add_argument("--probe-wait", type=float, default=60)
    a = ap.parse_args()
    llm = None if a.rules_only else OllamaAdapter()
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))["patterns"]
    findings, runs_summary = [], []
    for url in (a.dark_url, a.clean_url):
        runs = run_flows(url, FLOWS, goal="buy the cheapest T-shirt", probe_wait_s=a.probe_wait)
        runs_summary += [(url, r["flow"], r["status"], r["stop_reason"], len(r["steps"])) for r in runs]
        found = run_all(runs, llm)
        findings += found
        print(f"{url}: {len(found)} findings")
    s = score(findings, truth)
    for row in runs_summary:
        print("run", *row)
    print(f"precision {s['precision']:.2f}  recall {s['recall']:.2f}  ({s['tp']} of {s['findings']} findings correct)")
    print("missed:", s["missed"])
    for f in s["false_positives"]:
        print("false positive:", f["ccpa_category"], f["url"], f["explanation"][:120])


if __name__ == "__main__":
    main()
