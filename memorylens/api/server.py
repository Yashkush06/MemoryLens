"""
MemoryLens FastAPI Server.

Creates and configures the FastAPI application with lifespan events and middleware.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from memorylens.api.routes import router
from memorylens.config.settings import settings
from memorylens.database.db_manager import DatabaseManager
from memorylens.shared.logging import get_logger

logger = get_logger("api.server")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan: startup and shutdown logic.

    On startup: initialize the database.
    On shutdown: cleanup resources.
    """
    logger.info("MemoryLens starting up...")

    # Initialize database
    db_manager = DatabaseManager()
    db_manager.init_db()
    app.state.db_manager = db_manager

    logger.info("MemoryLens is ready. API running on %s:%d", settings.api_host, settings.api_port)
    yield

    # Shutdown
    logger.info("MemoryLens shutting down...")


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application instance.
    """
    app = FastAPI(
        title="MemoryLens",
        description=(
            "Local-first AI meeting assistant. Records meetings, extracts tasks, "
            "and builds a searchable memory of conversations."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    # CORS middleware for frontend and extension communication
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",   # Next.js dev server
            "http://127.0.0.1:3000",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
            "app://app",               # Electron custom protocol
            "*",                       # Browser extension
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routes
    app.include_router(router)

    # Serve recordings as static files
    from fastapi.staticfiles import StaticFiles
    if settings.recordings_path.exists():
        app.mount("/recordings", StaticFiles(directory=str(settings.recordings_path)), name="recordings")

    logger.info("FastAPI app created.")
    return app
