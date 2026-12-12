"""Live audit progress shared through files, so it works for a thread and for a Celery worker alike.

data/audits/<id>/progress.json holds the latest step; a 'stop' file there asks the run to stop.
"""
import json
import os
from pathlib import Path

from app.config import settings


def audit_dir(audit_id: int) -> Path:
    d = Path(settings.data_dir) / "audits" / str(audit_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def describe(step: dict) -> str:
    a = step.get("action") or {}
    if not a:
        return ""
    el = next((e for e in step["elements"] if e["id"] == a.get("id")), None)
    what = f' "{el["text"][:60]}"' if el else ""
    return f'{a.get("action")}{what}' + (f' ({a["reason"]})' if a.get("reason") else "")


def tracker(audit_id: int):
    """on_step callback for run_flow: writes progress, returns False once a stop was requested."""
    d, log = audit_dir(audit_id), []

    def on_step(run: dict, step: dict) -> bool:
        if len(run["steps"]) > 1 and (line := describe(run["steps"][-2])):
            log.append(f'{run["flow"]} step {run["steps"][-2]["index"] + 1}: {line}')
        state = {"flow": run["flow"], "step": step["index"] + 1, "url": step["url"],
                 "screenshot": f'/files/runs/{run["id"]}/{step["screenshot"]}', "log": log[-50:]}
        tmp = d / "progress.json.tmp"
        tmp.write_text(json.dumps(state))
        os.replace(tmp, d / "progress.json")  # readers never see a half-written file
        return not (d / "stop").exists()
    return on_step


def read(audit_id: int) -> dict | None:
    p = audit_dir(audit_id) / "progress.json"
    return json.loads(p.read_text()) if p.exists() else None


def request_stop(audit_id: int) -> None:
    (audit_dir(audit_id) / "stop").touch()


def stop_requested(audit_id: int) -> bool:
    return (audit_dir(audit_id) / "stop").exists()
