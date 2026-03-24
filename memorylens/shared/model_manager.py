"""
MemoryLens Model Manager.

Handles checking for and downloading required AI models (e.g., Whisper).
"""

import os
import threading
from pathlib import Path
from typing import Optional, Callable

from memorylens.config.settings import settings
from memorylens.shared.logging import get_logger

logger = get_logger("shared.model_manager")

class ModelManager:
    """Manages local AI models."""

    _download_progress = 0.0
    _is_downloading = False
    _download_error: Optional[str] = None

    @classmethod
    def is_model_present(cls, model_size: str = settings.whisper_model_size) -> bool:
        """Check if the specified Whisper model is available locally."""
        model_path = settings.models_path / f"whisper-{model_size}"
        if not model_path.exists():
            return False
        # Faster-Whisper models have: model.bin, config.json, tokenizer.json, vocabulary.*
        required_files = ["model.bin", "config.json", "tokenizer.json"]
        for fname in required_files:
            if not (model_path / fname).exists():
                return False
        return True

    @classmethod
    def get_status(cls) -> dict:
        """Get the current status of model availability and downloads."""
        return {
            "present": cls.is_model_present(),
            "is_downloading": cls._is_downloading,
            "progress": cls._download_progress,
            "error": cls._download_error,
            "model_size": settings.whisper_model_size
        }

    @classmethod
    def download_whisper_model(cls, model_size: str = settings.whisper_model_size) -> None:
        """Start downloading the Whisper model in a background thread.
        
        If the model is already present locally, this is a no-op.
        """
        # Skip if already present - no need to hit HuggingFace network
        if cls.is_model_present(model_size):
            logger.info("Whisper model '%s' already present. Skipping download.", model_size)
            cls._download_progress = 1.0
            return

        if cls._is_downloading:
            logger.warning("Download already in progress.")
            return

        def _do_download():
            cls._is_downloading = True
            cls._download_progress = 0.0
            cls._download_error = None

            try:
                import time
                from faster_whisper import download_model

                output_dir = settings.models_path / f"whisper-{model_size}"
                output_dir.mkdir(parents=True, exist_ok=True)

                logger.info("Starting download of Whisper model '%s' to %s", model_size, output_dir)

                # Expected approximate model sizes for progress tracking
                expected_sizes = {
                    "tiny": 155_000_000,
                    "tiny.en": 155_000_000,
                    "base": 295_000_000,
                    "base.en": 295_000_000,
                    "small": 980_000_000,
                    "small.en": 980_000_000,
                    "medium": 3_100_000_000,
                    "medium.en": 3_100_000_000,
                    "large-v2": 6_200_000_000,
                    "large-v3": 6_200_000_000,
                }
                total_expected = expected_sizes.get(model_size, 300_000_000)

                # Background monitor: track directory size to estimate progress
                def _monitor():
                    while cls._is_downloading and cls._download_progress < 1.0:
                        try:
                            current_size = sum(
                                f.stat().st_size for f in output_dir.rglob('*') if f.is_file()
                            )
                            if current_size > 0:
                                prog = current_size / total_expected
                                cls._download_progress = min(0.98, prog)
                        except Exception:
                            pass
                        time.sleep(0.5)

                monitor_thread = threading.Thread(target=_monitor, daemon=True)
                monitor_thread.start()

                # Use local_files_only first to avoid a network roundtrip if cached via HF
                try:
                    download_model(model_size, output_dir=str(output_dir), local_files_only=True)
                    logger.info("Whisper model '%s' loaded from local cache.", model_size)
                except Exception:
                    # Not in local cache, do the actual download
                    logger.info("Local cache miss. Downloading Whisper model '%s'...", model_size)
                    download_model(model_size, output_dir=str(output_dir), local_files_only=False)

                cls._download_progress = 1.0
                logger.info("Whisper model '%s' downloaded successfully.", model_size)

            except Exception as e:
                cls._download_error = str(e)
                logger.error("Failed to download Whisper model: %s", e)
            finally:
                cls._is_downloading = False

        thread = threading.Thread(target=_do_download, daemon=True)
        thread.start()
