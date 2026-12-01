"""LifeCache FastAPI application entry point."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.demo import router as demo_router
from app.api.events import router as events_router
from app.api.health import router as health_router
from app.api.memories import router as memories_router
from app.api.search import router as search_router
from app.config import get_settings
from app.database import init_db
from app.utils.logging import setup_logging


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger = setup_logging(settings.DEBUG)
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    init_db()
    logger.info("Starting %s backend (%s)", settings.APP_NAME, settings.APP_ENV)
    yield
    logger.info("Shutting down %s backend", settings.APP_NAME)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="LifeCache API",
        description="AI-Powered Personal Memory & Event Reconstruction System",
        version="0.2.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router, prefix=settings.API_PREFIX)
    app.include_router(memories_router, prefix=settings.API_PREFIX)
    app.include_router(events_router, prefix=settings.API_PREFIX)
    app.include_router(search_router, prefix=settings.API_PREFIX)
    app.include_router(demo_router, prefix=settings.API_PREFIX)
    return app


app = create_app()
