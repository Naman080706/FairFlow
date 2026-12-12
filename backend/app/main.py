import asyncio
import json
import threading
from collections import Counter
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select

from app import __version__, progress
from app.config import settings
from app.db import Audit, Finding, SessionLocal, migrate

migrate()
app = FastAPI(title="FairFlow", version=__version__)
Flow = Literal["purchase", "subscription", "cancellation", "account_deletion"]
RUNS = Path(settings.data_dir) / "runs"
RUNS.mkdir(parents=True, exist_ok=True)
app.mount("/files/runs", StaticFiles(directory=RUNS), name="run-files")


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


# shortcut: runs are read from data/runs/*/run.json; move to the audit/flow_run/step tables with the M2 findings API.
@app.get("/api/runs")
def list_runs() -> list[dict]:
    runs = [json.loads(p.read_text()) for p in RUNS.glob("*/run.json")]
    runs.sort(key=lambda r: (RUNS / r["id"] / "run.json").stat().st_mtime, reverse=True)
    return [{k: r[k] for k in ("id", "url", "flow", "status", "stop_reason")} | {"steps": len(r["steps"])}
            for r in runs]


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    path = RUNS / run_id / "run.json"
    if not run_id.isalnum() or not path.exists():
        raise HTTPException(404, "run not found")
    return json.loads(path.read_text())


class AuditIn(BaseModel):
    url: HttpUrl
    flows: list[Flow] = Field(min_length=1)
    goal: str = Field("", max_length=300)
    step_limit: int = Field(40, ge=1, le=200)  # FR-1.3
    time_limit_s: int = Field(600, ge=30, le=3600)


class ReviewIn(BaseModel):
    review_status: Literal["confirmed", "false_positive", "needs_review"]  # FR-5.2
    review_note: str = Field("", max_length=2000)


def db():
    with SessionLocal() as s:
        yield s


def start_audit(audit_id: int) -> None:
    """Queue on Celery when Redis is configured, else run in a background thread (local dev)."""
    if settings.redis_url:
        from app.workers import run_audit
        run_audit.delay(audit_id)
    else:
        from app.audit import execute
        threading.Thread(target=execute, args=(audit_id,), daemon=True).start()


def audit_out(a: Audit) -> dict:
    by_cat = Counter(f.ccpa_category for f in a.findings)
    return {"id": a.id, "url": a.url, "flows": a.flows, "goal": a.goal, "status": a.status, "error": a.error,
            "created_at": a.created_at, "started_at": a.started_at, "finished_at": a.finished_at,
            "llm_model": a.llm_model, "prompt_version": a.prompt_version, "temperature": a.temperature,
            "app_version": a.app_version, "findings": len(a.findings), "findings_by_category": dict(by_cat),
            "flow_runs": [{"id": r.id, "flow": r.flow_type, "status": r.status, "steps": r.step_count,
                           "stop_reason": r.stop_reason, "video": r.video_path and f"/files/runs/{r.run_key}/{r.video_path}",
                           "trace": r.trace_path and f"/files/runs/{r.run_key}/{r.trace_path}"} for r in a.flow_runs]}


def get_audit_or_404(audit_id: int, s) -> Audit:
    a = s.get(Audit, audit_id)
    if not a:
        raise HTTPException(404, "audit not found")
    return a


@app.post("/api/audits", status_code=201)
def create_audit(body: AuditIn, s=Depends(db)) -> dict:
    a = Audit(url=str(body.url), flows=list(dict.fromkeys(body.flows)), goal=body.goal,
              step_limit=body.step_limit, time_limit_s=body.time_limit_s)
    s.add(a)
    s.commit()
    start_audit(a.id)
    return audit_out(a)


@app.get("/api/audits")
def list_audits(s=Depends(db)) -> list[dict]:
    return [audit_out(a) for a in s.scalars(select(Audit).order_by(Audit.id.desc()))]


@app.get("/api/audits/{audit_id}")
def get_audit(audit_id: int, s=Depends(db)) -> dict:
    return audit_out(get_audit_or_404(audit_id, s))


@app.get("/api/audits/{audit_id}/steps")
def audit_steps(audit_id: int, s=Depends(db)) -> list[dict]:
    a = get_audit_or_404(audit_id, s)
    return [{"flow_run_id": r.id, "flow": r.flow_type, "steps": [
        {"id": st.id, "index": st.index, "url": st.url, "action": st.action, "cart": st.cart_state,
         "prices": st.prices, "screenshot": f"/files/runs/{r.run_key}/{st.screenshot_path}"} for st in r.steps]}
        for r in a.flow_runs]


def finding_out(f: Finding) -> dict:
    return {"id": f.id, "audit_id": f.audit_id, "step_id": f.step_id, "ccpa_category": f.ccpa_category,
            "detector": f.detector, "confidence": f.confidence, "bbox": f.bbox, "explanation": f.explanation,
            "evidence": [f"/files/runs/{p}" for p in f.evidence_paths], "url": f.step.url if f.step else None,
            "review_status": f.review_status, "review_note": f.review_note}


@app.get("/api/audits/{audit_id}/findings")
def audit_findings(audit_id: int, category: str | None = None, status: str | None = None,
                   s=Depends(db)) -> list[dict]:
    a = get_audit_or_404(audit_id, s)
    return [finding_out(f) for f in a.findings
            if (category is None or f.ccpa_category == category) and (status is None or f.review_status == status)]


@app.patch("/api/findings/{finding_id}")
def review_finding(finding_id: int, body: ReviewIn, s=Depends(db)) -> dict:
    f = s.get(Finding, finding_id)
    if not f:
        raise HTTPException(404, "finding not found")
    f.review_status, f.review_note = body.review_status, body.review_note
    s.commit()
    return finding_out(f)


@app.post("/api/audits/{audit_id}/stop", status_code=202)
def stop_audit(audit_id: int, s=Depends(db)) -> dict:
    get_audit_or_404(audit_id, s)
    progress.request_stop(audit_id)  # the run stops at its next step and keeps what it recorded
    return {"stopping": True}


@app.websocket("/ws/audits/{audit_id}")
async def audit_events(ws: WebSocket, audit_id: int):
    """US-02: pushes {status, progress} whenever either changes, until the audit ends."""
    await ws.accept()
    last = None
    try:
        while True:
            with SessionLocal() as s:
                a = s.get(Audit, audit_id)
                status = a.status if a else "missing"
            event = {"status": status, "progress": progress.read(audit_id)}
            if event != last:
                await ws.send_json(event)
                last = event
            if status in ("done", "failed", "missing"):
                break
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
    await ws.close()
