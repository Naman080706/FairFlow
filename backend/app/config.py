from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Local dev defaults need no services; Docker Compose sets Postgres and Redis.
    database_url: str = "sqlite:///./fairflow.db"
    redis_url: str = ""  # empty: Celery runs tasks in-process
    ollama_url: str = "http://localhost:11434"
    data_dir: str = "./data"  # screenshots, videos, traces, PDFs


settings = Settings()
