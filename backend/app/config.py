"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized configuration for LifeCache backend."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    APP_NAME: str = "LifeCache"
    APP_ENV: str = "development"
    DEBUG: bool = True
    API_PREFIX: str = "/api"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database & Storage
    USE_SUPABASE: bool = False
    LOCAL_DATABASE_URL: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'lifecache.db').as_posix()}"
    LOCAL_UPLOAD_DIR: str = str(BACKEND_DIR / "uploads")

    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_DB_URL: str = ""
    SUPABASE_STORAGE_BUCKET: str = "lifecache-media"
    REQUIRE_AUTH: bool = False

    # Security & Uploads
    MAX_UPLOAD_SIZE_MB: int = 25
    CORS_ORIGINS: List[str] = Field(default_factory=lambda: ["*"])

    # AI Models
    ENABLE_AI_MODELS: bool = True
    TEXT_EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    IMAGE_EMBEDDING_MODEL: str = "ViT-B-32"
    IMAGE_EMBEDDING_PRETRAINED: str = "laion2b_s34b_b79k"
    OCR_ENGINE: str = "auto"
    ENABLE_SPEECH_TO_TEXT: bool = False
    WHISPER_MODEL_SIZE: str = "small"

    # Event Reconstruction Weights
    WEIGHT_TEMPORAL: float = 0.25
    WEIGHT_SEMANTIC: float = 0.35
    WEIGHT_ENTITY: float = 0.20
    WEIGHT_GEO: float = 0.20

    # Optional Ollama LLM
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:3b"
    OLLAMA_TIMEOUT_SECONDS: int = 30

    @model_validator(mode="after")
    def validate_weights(self) -> "Settings":
        total = (
            self.WEIGHT_TEMPORAL
            + self.WEIGHT_SEMANTIC
            + self.WEIGHT_ENTITY
            + self.WEIGHT_GEO
        )
        if abs(total - 1.0) > 1e-6:
            # Normalize weights gracefully so custom ratios always sum to 1.0
            if total > 0:
                self.WEIGHT_TEMPORAL /= total
                self.WEIGHT_SEMANTIC /= total
                self.WEIGHT_ENTITY /= total
                self.WEIGHT_GEO /= total
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def upload_path(self) -> Path:
        path = Path(self.LOCAL_UPLOAD_DIR)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def active_database_url(self) -> str:
        if self.USE_SUPABASE and self.SUPABASE_DB_URL:
            return self.SUPABASE_DB_URL
        return self.LOCAL_DATABASE_URL


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
