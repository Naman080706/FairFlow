# FairFlow

FairFlow walks through a shopping website like a real customer and reports dark patterns, mapped to India's CCPA Guidelines for Prevention and Regulation of Dark Patterns (2023), with screenshot and video evidence for every finding.

## Run locally (no Docker)

Development needs only Python and Node. By default the backend uses a SQLite file, and Celery tasks run in-process (no Redis). For the LLM, install [Ollama](https://ollama.com) natively or use a cloud model.

Start the API, the web app and the demo shop in three terminals (commands below). The web app is at http://localhost:5173 and the demo shop at http://localhost:8100.

## Run with Docker (full stack: Postgres, Redis, Ollama)

```
docker compose up --build
```

| Service | URL |
|---------|-----|
| Web app | http://localhost:5173 |
| API (OpenAPI docs) | http://localhost:8000/docs |

The local LLM models are pulled once, after the stack is up:

```
docker compose exec ollama ollama pull qwen2.5vl:7b
docker compose exec ollama ollama pull qwen2.5:7b-instruct   # default agent model; set LLM_MODEL to change
```

## Develop

Backend (Python 3.12):

```
cd backend
python -m venv .venv && .venv/Scripts/activate   # Windows; use .venv/bin/activate elsewhere
pip install -r requirements.txt
python -m pytest
uvicorn app.main:app --reload --port 8000
```

Demo shop (add `DEMO_MODE=clean` to the environment to remove every planted pattern):

```
cd demo_shop
pip install -r requirements.txt
uvicorn app:app --port 8100
```

Frontend:

```
cd frontend
npm install
npm run dev
```

## Run an audit

With the API, Ollama and the demo shop running, open http://localhost:5173, choose **New audit**, pick the flows and press **Start audit**. The audit page shows the live run, then the flow timeline (review each finding there), evidence views and the compliance summary with PDF, CSV and JSON export. **Log in first** opens a browser window for sites that need an account; it works when the API runs on your own machine, not inside Docker.

The same through the API:

```
curl -X POST http://localhost:8000/api/audits -H "Content-Type: application/json" -d "{\"url\": \"http://localhost:8100\", \"flows\": [\"purchase\", \"subscription\", \"cancellation\", \"account_deletion\"], \"goal\": \"buy the cheapest T-shirt\"}"
```

Then poll `GET /api/audits/{id}`, read `GET /api/audits/{id}/findings` (filter with `?category=` or `?status=`) and review with `PATCH /api/findings/{id}`. All endpoints are listed at http://localhost:8000/docs.

## Evaluate on the demo shop

Run a second demo shop in clean mode on port 8103, then score every detector against `demo_shop/ground_truth.json`:

```
cd backend
python -m app.eval.demo_shop http://localhost:8100 http://localhost:8103
```

Add `--rules-only` to run the detectors without the LLM. Findings on the clean shop count as false positives.

## Layout

- `backend/` FastAPI API and Celery worker
  - `app/agent/` Playwright agent, rule steps, payment guard
  - `app/detectors/` 4 static and 5 dynamic dark-pattern detectors, one `Detector` interface
  - `app/audit.py` audit pipeline; `app/db.py` + `migrations/` database (Alembic)
  - `app/eval/` precision and recall against the demo shop's ground truth
- `frontend/` React + TypeScript + Vite web app
- `demo_shop/` test store with planted dark patterns and a clean mode
- `docker-compose.yml` Postgres, Redis, Ollama, API, worker, web
