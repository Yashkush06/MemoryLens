"""
MemoryLens Audio Manager.

Orchestrates audio recording lifecycle and manages file paths.
"""

from pathlib import Path
from typing import Optional

from memorylens.audio.recorder import AudioRecorder
from memorylens.shared.logging import get_logger

logger = get_logger("audio.audio_manager")


class AudioManager:
    """High-level audio management for the MemoryLens agent."""

    def __init__(self, recorder: Optional[AudioRecorder] = None) -> None:
        """
        Initialize the audio manager.

        Args:
            recorder: An AudioRecorder instance. Created automatically if not provided.
        """
        self.recorder = recorder or AudioRecorder()
        self._current_recording_path: Optional[Path] = None
        logger.info("AudioManager initialized.")

    @property
    def is_recording(self) -> bool:
        """Check if a recording is currently in progress."""
        return self.recorder.is_recording

    @property
    def current_recording_path(self) -> Optional[Path]:
        """Get the path of the current or last recording."""
        return self._current_recording_path

    def start_meeting_recording(self) -> Path:
        """
        Start recording a meeting.

        Returns:
            Path where the recording will be saved.
        """
        logger.info("Starting meeting recording...")
        self._current_recording_path = self.recorder.start_recording()
        return self._current_recording_path

    def stop_meeting_recording(self) -> Optional[Path]:
        """
        Stop the current meeting recording.

        Returns:
            Path to the saved recording file.
        """
        logger.info("Stopping meeting recording...")
        path = self.recorder.stop_recording()
        if path:
            self._current_recording_path = path
        return path

    def get_recording_file(self) -> Optional[Path]:
        """Get the path to the most recent recording file."""
        if self._current_recording_path and self._current_recording_path.exists():
            return self._current_recording_path
        return None
