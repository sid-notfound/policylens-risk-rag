from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    openrouter_model: str = "z-ai/glm-5.3:free"
    admin_token: str = "change-me"
    enable_rerank: bool = True
    as_of_date: str = "2026-12-17"
    ask_rate_limit_per_hour: int = 20
    fastembed_cache_path: str = str(ROOT / ".fastembed_cache")
    database_path: str = str(ROOT / "data" / "policylens.db")
    qdrant_path: str = str(ROOT / "qdrant_data")
    docs_dir: str = str(ROOT / "data" / "docs")
    questions_path: str = str(ROOT / "data" / "questions.jsonl")
    catalog_path: str = str(ROOT / "data" / "catalog.json")
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    embedding_dim: int = 384
    rrf_k: int = 60
    retrieve_k: int = 20
    answer_k: int = 5
    collection_name: str = "policylens_chunks"


@lru_cache
def get_settings() -> Settings:
    return Settings()
