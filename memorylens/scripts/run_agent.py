#!/usr/bin/env python3
"""
MemoryLens Agent Runner.

Entry point to start the MemoryLens backend agent.
Initializes configuration, database, and starts the FastAPI server.

Usage:
    python scripts/run_agent.py
"""

import sys
from pathlib import Path

# Ensure the project root (parent of memorylens/) is on sys.path so imports work
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

import uvicorn

from memorylens.api.server import create_app
from memorylens.config.settings import settings
from memorylens.shared.logging import get_logger
from memorylens.shared.utils import ensure_directory

logger = get_logger("agent")


def main() -> None:
    """Start the MemoryLens agent."""
    logger.info("=" * 60)
    logger.info("  MemoryLens v0.1.0 — AI Meeting Memory Assistant")
    logger.info("=" * 60)
    logger.info("")
    logger.info("  Database : %s", settings.database_url)
    logger.info("  Recordings: %s", settings.recordings_path)
    logger.info("  Whisper  : %s (%s)", settings.whisper_model_size, settings.whisper_device)
    logger.info("  API      : http://%s:%d", settings.api_host, settings.api_port)
    logger.info("  Ollama   : %s (enabled=%s)", settings.ollama_url, settings.use_ollama)
    logger.info("")

    # Ensure directories exist
    ensure_directory(settings.recordings_path)

    # Create FastAPI app
    app = create_app()

    # Start server
    uvicorn.run(
        app,
        host=settings.api_host,
        port=settings.api_port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
