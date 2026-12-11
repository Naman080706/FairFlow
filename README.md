# FairFlow

FairFlow walks through a shopping website like a real customer and reports dark patterns, mapped to India's CCPA Guidelines for Prevention and Regulation of Dark Patterns (2023), with screenshot and video evidence for every finding.

## Run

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
docker compose exec ollama ollama pull qwen2.5:7b-instruct
```

## Develop

Backend (Python 3.12):

```
cd backend
python -m venv .venv && .venv/Scripts/activate   # Windows; use .venv/bin/activate elsewhere
pip install -r requirements.txt
python -m pytest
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
- `docker-compose.yml` Postgres, Redis, Ollama, API, worker, web
