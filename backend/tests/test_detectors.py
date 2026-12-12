"""All four flows on the demo shop, then every detector, scored against ground_truth.json."""
import json
from pathlib import Path

import pytest

from app import audit
from app.agent import runner
from app.detectors import run_all
from app.eval.scoring import score

TRUTH = json.loads((Path(__file__).parents[2] / "demo_shop" / "ground_truth.json").read_text(encoding="utf-8"))["patterns"]
FLOWS = ["purchase", "subscription", "cancellation", "account_deletion"]


def pick_tshirt(task, history, snap, shot):
    """Stands in for the LLM: picks the product, otherwise says done. Rule steps do the rest."""
    if "/product/" not in snap["url"] and not any("/product/" in h for h in history) and "Buy one" in task:
        for e in snap["elements"]:
            if e["text"].startswith("Cotton T-shirt"):
                history.append("/product/")
                return {"action": "click", "id": e["id"]}
    return {"action": "done"}


@pytest.fixture(scope="module")
def runs(shop_url, clean_shop_url, tmp_path_factory):
    data = tmp_path_factory.mktemp("data")
    mp = pytest.MonkeyPatch()
    mp.setattr(runner.settings, "data_dir", str(data))
    out = {u: audit.run_flows(u, FLOWS, plan=pick_tshirt, delay_s=0, probe_wait_s=3)
           for u in (shop_url, clean_shop_url)}
    mp.undo()
    return out


def test_flows_complete(runs, shop_url):
    for rs in runs.values():
        assert [r["flow"] for r in rs] == FLOWS
        assert rs[0]["stop_reason"].startswith("payment guard")
        assert all(r["status"] == "completed" for r in rs), [(r["flow"], r["stop_reason"]) for r in rs]
    from urllib.parse import urlsplit
    probed = [urlsplit(p["url"]).path for r in runs[shop_url] for p in r["probes"]]
    assert probed and len(probed) == len(set(probed))  # each page probed once per audit
    cancel = runs[shop_url][2]
    assert "Not active" in cancel["steps"][-1]["page_text"]


def test_precision_and_recall_on_demo_shop(runs, shop_url, clean_shop_url):
    dark, clean = run_all(runs[shop_url]), run_all(runs[clean_shop_url])
    s = score(dark + clean, TRUTH)
    fps = [(f["ccpa_category"], f["url"], f["explanation"]) for f in s["false_positives"]]
    assert not clean, [(f["ccpa_category"], f["explanation"]) for f in clean]
    assert s["precision"] >= 0.8, fps  # M2 exit criterion
    assert s["recall"] >= 0.7, s["missed"]  # PRD success metric


def test_static_only_baseline_finds_less(runs, shop_url):
    full, static = run_all(runs[shop_url]), run_all(runs[shop_url], dynamic=False)
    assert len(static) < len(full)
    assert {f["ccpa_category"] for f in static} <= {"confirm_shaming", "interface_interference",
                                                    "trick_question", "disguised_ads", "basket_sneaking"}
