"""Audit pipeline: run the chosen flows in order on one site, then the detectors."""
from pathlib import Path

from app.agent.runner import FLOWS, run_flow
from app.config import settings

ORDER = list(FLOWS)  # sign up before cancelling, delete the account last


def run_flows(url: str, flows: list[str], goal: str = "", plan=None, storage_state: str | None = None,
              **kw) -> list[dict]:
    """Each flow starts with the browser session the previous one ended with (logged in, subscribed)."""
    runs = []
    for flow in sorted(flows, key=ORDER.index):
        run = run_flow(url, flow, goal if flow == "purchase" else "", plan=plan, storage_state=storage_state, **kw)
        storage_state = str(Path(settings.data_dir) / "runs" / run["id"] / run["storage_state"])
        runs.append(run)
    return runs
