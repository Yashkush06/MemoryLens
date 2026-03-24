"""
MemoryLens Shared Utilities.

Common helper functions used across modules.
"""

import uuid
from datetime import datetime, timezone
from pathlib import Path


def generate_id() -> str:
    """Generate a unique identifier string."""
    return uuid.uuid4().hex


def timestamp_now() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


def ensure_directory(path: Path) -> Path:
    """
    Ensure a directory exists, creating it if necessary.

    Args:
        path: Directory path to ensure exists.

    Returns:
        The same path, guaranteed to exist.
    """
    path.mkdir(parents=True, exist_ok=True)
    return path


def format_timestamp(seconds: float) -> str:
    """
    Format seconds into MM:SS string.

    Args:
        seconds: Time in seconds.

    Returns:
        Formatted time string.
    """
    minutes = int(seconds // 60)
    secs = int(seconds % 60)
    return f"{minutes:02d}:{secs:02d}"
