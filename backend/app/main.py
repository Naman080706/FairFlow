import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import settings

app = FastAPI(title="FairFlow", version=__version__)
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
