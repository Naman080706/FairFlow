from fastapi import FastAPI

from app import __version__

app = FastAPI(title="FairFlow", version=__version__)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}
