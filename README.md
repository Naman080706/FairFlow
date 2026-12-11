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

## Layout

- `backend/` FastAPI API and Celery worker
- `frontend/` React + TypeScript + Vite web app
- `demo_shop/` test store with planted dark patterns and a clean mode
- `docker-compose.yml` Postgres, Redis, Ollama, API, worker, web
