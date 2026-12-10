from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.auth_routes import admin_router
from app.api.auth_routes import router as auth_router
from app.api.history import router as history_router
from app.api.routes import router
from app.api.search_jobs import router as search_jobs_router
from app.api.usage import router as usage_router
from app.config import get_settings
from app.db import get_session_factory, init_db
from app.services.auth import ensure_admin
from app.services.search_jobs import mark_interrupted_jobs

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with get_session_factory()() as session:
        ensure_admin(session, settings)
    # A background run cannot survive a restart: report it instead of leaving it "running".
    mark_interrupted_jobs()
    yield


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(search_jobs_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(history_router)
app.include_router(usage_router)
