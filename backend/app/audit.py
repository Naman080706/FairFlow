"""Audit pipeline: run the chosen flows in order on one site, then the detectors, and save it all."""
import traceback
from pathlib import Path

from app import __version__
from app.agent import runner
from app.agent.runner import FLOWS, run_flow
from app.config import settings
from app.db import Audit, Finding, FlowRun, Probe, SessionLocal, Step, now
from app.detectors import run_all
from app.detectors.static import PROMPT_VERSION as STATIC_PROMPTS

ORDER = list(FLOWS)  # sign up before cancelling, delete the account last
DOM_KEYS = ("title", "heading", "elements", "texts", "urgency", "ads", "page_text")


def run_flows(url: str, flows: list[str], goal: str = "", plan=None, storage_state: str | None = None,
              **kw) -> list[dict]:
    """Each flow starts with the browser session the previous one ended with (logged in, subscribed)."""
    runs = []
    for flow in sorted(flows, key=ORDER.index):
        run = run_flow(url, flow, goal if flow == "purchase" else "", plan=plan, storage_state=storage_state, **kw)
        storage_state = str(Path(settings.data_dir) / "runs" / run["id"] / run["storage_state"])
        runs.append(run)
    return runs


def execute(audit_id: int, plan=None, llm="default", **kw) -> None:
    """Run one audit end to end. llm=None runs the detectors on rules only."""
    with SessionLocal() as db:
        audit = db.get(Audit, audit_id)
        audit.status, audit.started_at = "running", now()
        audit.llm_model, audit.temperature, audit.app_version = settings.llm_model, 0.0, __version__
        audit.prompt_version = f"{runner.PROMPT_VERSION}+{STATIC_PROMPTS}"
        db.commit()
        try:
            if llm == "default":
                from app.llm.ollama import OllamaAdapter
                llm = OllamaAdapter()
            runs = run_flows(audit.url, audit.flows, audit.goal, plan=plan, step_limit=audit.step_limit,
                             time_limit_s=audit.time_limit_s, **kw)
            save(db, audit, runs, run_all(runs, llm))
            audit.status = "done"
        except Exception:  # keep what was saved and tell the user why it stopped
            db.rollback()
            audit = db.get(Audit, audit_id)
            audit.status, audit.error = "failed", traceback.format_exc(limit=3)
        audit.finished_at = now()
        db.commit()


def save(db, audit: Audit, runs: list[dict], findings: list[dict]) -> None:
    step_ids = {}
    for run in runs:
        fr = FlowRun(audit=audit, run_key=run["id"], flow_type=run["flow"], status=run["status"],
                     step_count=len(run["steps"]), stop_reason=run["stop_reason"],
                     video_path=run.get("video"), trace_path=run.get("trace"))
        db.add(fr)
        for s in run["steps"]:
            step = Step(flow_run=fr, index=s["index"], url=s["url"], action=s["action"],
                        screenshot_path=s["screenshot"], dom_snapshot={k: s.get(k) for k in DOM_KEYS},
                        cart_state=s.get("cart", {}), prices=s.get("prices", []))
            db.add(step)
            step_ids[(run["id"], s["index"])] = step
        for pr in run.get("probes", []):  # attached to the first step that showed the page
            first = next(s for s in run["steps"] if s["url"] == pr["url"])
            step_ids[(run["id"], first["index"])].probes.append(Probe(
                probe_type="reload_and_fresh_context", result=pr,
                screenshot_path=(pr.get("screenshots") or [None])[0]))
    for f in findings:
        db.add(Finding(audit=audit, step=step_ids.get((f["run_id"], f["step_index"])),
                       ccpa_category=f["ccpa_category"], detector=f["detector"], confidence=f["confidence"],
                       bbox=f["bbox"], explanation=f["explanation"],
                       evidence_paths=[f"{f['run_id']}/{p}" for p in f["evidence"]]))
