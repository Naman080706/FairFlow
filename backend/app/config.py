from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Local dev defaults need no services; Docker Compose sets Postgres and Redis.
    database_url: str = "sqlite:///./fairflow.db"
    redis_url: str = ""  # empty: Celery runs tasks in-process
    ollama_url: str = "http://localhost:11434"
    llm_model: str = "qwen2.5:7b-instruct"  # PRD text model; the vision model qwen2.5vl:7b needs ~8 GB VRAM
    llm_vision: bool = False  # send screenshots to the model
    data_dir: str = str(Path(__file__).resolve().parents[2] / "data")  # screenshots, videos, traces, PDFs


settings = Settings()
