"""
MemoryLens Whisper Engine.

Wrapper around Faster-Whisper for local speech-to-text transcription.
"""

from pathlib import Path
from typing import Optional

from memorylens.config.settings import settings
from memorylens.shared.logging import get_logger

logger = get_logger("transcription.whisper_engine")


class TranscriptSegment:
    """Represents a single transcription segment."""

    def __init__(
        self,
        start: float,
        end: float,
        text: str,
        speaker: str = "unknown",
    ) -> None:
        self.start = start
        self.end = end
        self.text = text
        self.speaker = speaker

    def to_dict(self) -> dict:
        """Convert to dictionary representation."""
        return {
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "speaker": self.speaker,
        }

    def __repr__(self) -> str:
        return f"<TranscriptSegment({self.start:.2f}-{self.end:.2f} [{self.speaker}]: {self.text[:50]})>"


class WhisperEngine:
    """Faster-Whisper based transcription engine."""

    def __init__(
        self,
        model_size: str = settings.whisper_model_size,
        device: str = settings.whisper_device,
        compute_type: str = settings.whisper_compute_type,
    ) -> None:
        """
        Initialize the Whisper engine.

        Args:
            model_size: Whisper model size (tiny, base, small, medium, large-v2).
            device: Computation device ('cpu' or 'cuda').
            compute_type: Compute type ('int8', 'float16', 'float32').
        """
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None
        logger.info(
            "WhisperEngine configured: model=%s, device=%s, compute=%s",
            model_size, device, compute_type,
        )

    def load_model(self) -> None:
        """Load the Faster-Whisper model into memory."""
        try:
            from faster_whisper import WhisperModel

            logger.info("Loading Whisper model from '%s'...", settings.whisper_model_path)
            self._model = WhisperModel(
                str(settings.whisper_model_path),
                device=self.device,
                compute_type=self.compute_type,
                local_files_only=True,  # Ensure it doesn't try to download automatically here
            )
            logger.info("Whisper model loaded successfully.")
        except ImportError:
            logger.error(
                "faster-whisper is not installed. "
                "Install it with: pip install faster-whisper"
            )
            raise
        except Exception as e:
            logger.error("Failed to load Whisper model: %s", e)
            raise

    def transcribe(
        self,
        audio_path: str | Path,
        language: Optional[str] = None,
    ) -> list[TranscriptSegment]:
        """
        Transcribe an audio file.

        Args:
            audio_path: Path to the audio file.
            language: Optional language code (e.g., 'en'). Auto-detected if None.

        Returns:
            List of TranscriptSegment objects with timestamps.
        """
        if self._model is None:
            self.load_model()

        audio_path = str(audio_path)
        logger.info("Transcribing: %s", audio_path)

        segments, info = self._model.transcribe(
            audio_path,
            language=language,
            beam_size=5,
            vad_filter=True,
        )

        logger.info(
            "Detected language: %s (probability: %.2f)",
            info.language, info.language_probability,
        )

        transcript_segments: list[TranscriptSegment] = []
        for segment in segments:
            ts = TranscriptSegment(
                start=segment.start,
                end=segment.end,
                text=segment.text.strip(),
            )
            transcript_segments.append(ts)
            logger.debug("[%.2f → %.2f] %s", ts.start, ts.end, ts.text)

        logger.info("Transcription complete: %d segments.", len(transcript_segments))
        return transcript_segments
