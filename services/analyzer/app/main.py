import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.api.v1.health import router as health_router
from app.api.v1.scan import router as scan_router
from app.api.v1.diagnose import router as diagnose_router
from app.api.v1.patch import router as patch_router
from app.api.v1.sandbox import router as sandbox_router
from app.api.v1.projects import router as projects_router
from app.api.v1.history import router as history_router
from app.api.v1.retrieval import router as retrieval_router
from app.api.v1.agent import router as agent_router

logger = logging.getLogger("logpilot.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan context manager — runs startup and shutdown logic.

    Beginner note — What is a "lifespan"?
    ────────────────────────────────────────
    A lifespan function runs code when the server starts (before the first
    request) and when it shuts down (after the last request).

    We use it to:
    1. STARTUP: Create database tables if they don't exist yet.
       Think of it like setting up your workbench before you start working.
    2. SHUTDOWN: Close database connections cleanly.
       Like putting tools away at the end of the day.
    """
    # ── STARTUP ──────────────────────────────────────────────────────────────
    logger.info("LogPilot AI starting up — initializing database...")
    try:
        from app.db.engine import create_all_tables
        await create_all_tables()
        logger.info("Database ready.")
    except Exception as exc:
        logger.error("Database initialization failed: %s", exc)
        # We don't crash the app — the DB might be temporarily unavailable.
        # Routes that need the DB will fail gracefully with appropriate errors.

    yield  # ← The application runs here, handling requests

    # ── SHUTDOWN ─────────────────────────────────────────────────────────────
    logger.info("LogPilot AI shutting down — closing database connections...")
    try:
        from app.db.engine import dispose_engine
        await dispose_engine()
    except Exception as exc:
        logger.warning("Database shutdown error (non-critical): %s", exc)


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Intelligent Bug Diagnosis and Static Analysis Microservice for LogPilot AI",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS middleware configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routes — existing (unchanged contracts)
app.include_router(health_router, prefix="/api/v1")
app.include_router(scan_router, prefix="/api/v1")
app.include_router(diagnose_router, prefix="/api/v1")
app.include_router(patch_router, prefix="/api/v1")
app.include_router(sandbox_router, prefix="/api/v1")

# New persistence & Milestone 8 retrieval/agent orchestration routes
app.include_router(projects_router, prefix="/api/v1")
app.include_router(history_router, prefix="/api/v1")
app.include_router(retrieval_router, prefix="/api/v1")
app.include_router(agent_router, prefix="/api/v1")


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint directing developers to documentation and health check."""
    return {
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "docs": "/docs",
        "health": "/api/v1/health",
        "projects": "/api/v1/projects",
        "history": "/api/v1/history/scans",
        "retrieval": "/api/v1/retrieval/context",
        "agent": "/api/v1/agent/orchestrate",
    }
