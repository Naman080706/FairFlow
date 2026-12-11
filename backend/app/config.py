from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://fairflow:fairflow@localhost:5432/fairflow"
    redis_url: str = "redis://localhost:6379/0"
    ollama_url: str = "http://localhost:11434"
    data_dir: str = "./data"  # screenshots, videos, traces, PDFs


settings = Settings()
