"""
MemoryLens Structured Logging.

Provides a consistent logging setup across all modules.
All log messages are prefixed with [MemoryLens] for easy filtering.

Includes a ``PipelineLogger`` utility for standardised pipeline stage
start / complete messages with automatic elapsed-time tracking.
"""

import logging
import sys
import time
from typing import Optional

from memorylens.config.settings import settings


_initialized: bool = False

# ─── Default format ──────────────────────────────────────────────
# Override via MEMORYLENS_LOG_FORMAT env-var or settings.log_format.
_DEFAULT_FORMAT = "[MemoryLens] %(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def _setup_root_logger() -> None:
    """Configure the root logger for MemoryLens once."""
    global _initialized
    if _initialized:
        return

    root_logger = logging.getLogger("memorylens")
    root_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.DEBUG)

    fmt = settings.log_format if settings.log_format != "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s" else _DEFAULT_FORMAT
    formatter = logging.Formatter(fmt, datefmt=_DATE_FORMAT)
    console_handler.setFormatter(formatter)

    root_logger.addHandler(console_handler)
    _initialized = True


def get_logger(name: str) -> logging.Logger:
    """
    Get a namespaced logger for a MemoryLens module.

    Args:
        name: Module name (e.g., 'audio.recorder').

    Returns:
        A configured Logger instance.
    """
    _setup_root_logger()
    return logging.getLogger(f"memorylens.{name}")


# ─────────────────────────────────────────────────────────────────
# PipelineLogger — structured stage-level logging with timing
# ─────────────────────────────────────────────────────────────────

class PipelineLogger:
    """
    Structured logging helper for multi-stage pipelines.

    Standardises "started / completed in X.X seconds" messages and
    collects per-stage timings into a dict.

    Usage::

        pl = PipelineLogger("meeting_processing", logger)
        pl.pipeline_started(meeting_id=42)

        pl.stage_start("Transcription")
        # ... do work ...
        pl.stage_complete("Transcription", segments=128)

        timings = pl.pipeline_complete()
    """

    def __init__(self, pipeline_name: str, logger: logging.Logger) -> None:
        self._name = pipeline_name
        self._log = logger
        self._pipeline_start: float = 0.0
        self._stage_start: float = 0.0
        self._timings: dict[str, float] = {}

    # ── Pipeline lifecycle ────────────────────────────────────────

    def pipeline_started(self, **context) -> None:
        """Log that the pipeline has started."""
        self._pipeline_start = time.time()
        ctx = ", ".join(f"{k}={v}" for k, v in context.items()) if context else ""
        self._log.info("Meeting processing started%s", f" ({ctx})" if ctx else "")

    def pipeline_complete(self) -> dict[str, float]:
        """Log pipeline completion with total elapsed time. Returns timings dict."""
        total = time.time() - self._pipeline_start
        self._timings["total"] = round(total, 2)
        self._log.info(
            "Meeting processing completed in %.1f seconds", total,
        )
        return dict(self._timings)

    # ── Stage lifecycle ───────────────────────────────────────────

    def stage_start(self, stage_name: str) -> None:
        """Log that a pipeline stage has started."""
        self._stage_start = time.time()
        self._log.info("%s started", stage_name)

    def stage_complete(self, stage_name: str, **details) -> float:
        """
        Log that a pipeline stage has completed with elapsed time.

        Args:
            stage_name: Human-readable stage name (e.g. "Transcription").
            **details: Extra k=v pairs to include in the log line.

        Returns:
            Elapsed time in seconds for this stage.
        """
        elapsed = time.time() - self._stage_start
        self._timings[stage_name.lower().replace(" ", "_")] = round(elapsed, 2)

        detail_str = ""
        if details:
            detail_str = " — " + ", ".join(f"{k}={v}" for k, v in details.items())

        self._log.info(
            "%s completed in %.1f seconds%s",
            stage_name, elapsed, detail_str,
        )
        return elapsed

    def stage_info(self, message: str, *args) -> None:
        """Log an informational message within a stage."""
        self._log.info(message, *args)

    def stage_warning(self, message: str, *args) -> None:
        """Log a warning within a stage."""
        self._log.warning(message, *args)

    def stage_error(self, message: str, *args) -> None:
        """Log an error within a stage."""
        self._log.error(message, *args)
