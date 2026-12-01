"""Health check endpoint."""

from datetime import datetime, timezone
from fastapi import APIRouter

from app.config import get_settings

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check():
    """Return backend health and active capability status."""
    settings = get_settings()
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database_mode": "supabase" if settings.USE_SUPABASE else "local_sqlite",
        "ai_models_enabled": settings.ENABLE_AI_MODELS,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
