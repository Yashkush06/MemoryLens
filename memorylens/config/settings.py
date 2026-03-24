"""
MemoryLens Settings Module.

Centralized configuration using pydantic-settings.
All settings can be overridden via environment variables prefixed with MEMORYLENS_.
"""

import os
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application-wide settings for MemoryLens."""

    @property
    def base_dir(self) -> Path:
        import sys
        if getattr(sys, "frozen", False):
            # If running as PyInstaller bundled executable, use %APPDATA%/MemoryLens
            app_data = os.getenv("APPDATA", os.path.expanduser("~"))
            path = Path(app_data) / "MemoryLens"
        else:
            path = Path(__file__).resolve().parent.parent
        
        path.mkdir(parents=True, exist_ok=True)
        return path

    database_path: str = "memorylens.db"
    recordings_dir: str = "recordings"
    models_dir_name: str = "models"

    # --- API ---
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_cors_origins: list[str] = ["*"]

    # --- Whisper ---
    whisper_model_size: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_chunk_duration: float = 60.0   # seconds per chunk for parallel mode
    whisper_max_workers: int = 0           # 0 = auto (CPU core count)
    whisper_use_chunked: bool = True       # enable chunked parallel transcription

    # --- Audio ---
    audio_sample_rate: int = 16000
    audio_channels: int = 1

    # --- Ollama (optional LLM) ---
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llama3"
    use_ollama: bool = False

    # --- Logging ---
    log_level: str = "INFO"
    log_format: str = "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"

    @property
    def models_path(self) -> Path:
        """Return the absolute path to the models directory."""
        path = self.base_dir / self.models_dir_name
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def whisper_model_path(self) -> Path:
        """Return the path to the current Whisper model."""
        return self.models_path / f"whisper-{self.whisper_model_size}"

    model_config = {
        "env_prefix": "MEMORYLENS_",
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
        "arbitrary_types_allowed": True,
    }

    @property
    def database_url(self) -> str:
        """Return the full SQLite database URL."""
        db_path = self.base_dir / self.database_path
        return f"sqlite:///{db_path}"

    @property
    def recordings_path(self) -> Path:
        """Return the absolute path to the recordings directory."""
        return self.base_dir / self.recordings_dir


# Global singleton
settings = Settings()
