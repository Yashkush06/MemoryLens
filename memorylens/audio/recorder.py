"""
MemoryLens Audio Recorder.

Records microphone + system (loopback) audio simultaneously and mixes
them into a single WAV file so all meeting participants are captured.

System audio is captured via the `soundcard` library, which uses
Windows Core Audio (WASAPI) loopback directly through COM — the most
reliable method on Windows. No Stereo Mix required.
"""

import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np
import sounddevice as sd
import soundfile as sf

from memorylens.config.settings import settings
from memorylens.shared.logging import get_logger
from memorylens.shared.utils import ensure_directory

logger = get_logger("audio.recorder")


class AudioRecorder:
    """
    Records meeting audio from microphone and system output simultaneously.

    - Microphone: captured via sounddevice (default input device).
    - System audio: captured via soundcard library's loopback recorder
      (taps the default speaker output directly).

    Both streams are mixed into a single mono WAV file.
    """

    def __init__(
        self,
        sample_rate: int = settings.audio_sample_rate,
        channels: int = 1,
        output_dir: Optional[Path] = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.output_dir = output_dir or settings.recordings_path
        ensure_directory(self.output_dir)

        self._mic_frames: list[np.ndarray] = []
        self._sys_frames: list[np.ndarray] = []

        self._mic_stream: Optional[sd.InputStream] = None

        self._is_recording: bool = False
        self._lock = threading.Lock()
        self._current_file: Optional[Path] = None
        self._sys_thread: Optional[threading.Thread] = None

        # Check if soundcard loopback is available
        self._has_loopback = False
        try:
            import soundcard as sc
            speaker = sc.default_speaker()
            if speaker:
                self._has_loopback = True
                logger.info(
                    "AudioRecorder: soundcard loopback available via '%s'.",
                    speaker.name,
                )
        except Exception as e:
            logger.warning("AudioRecorder: soundcard loopback unavailable: %s", e)

        logger.info(
            "AudioRecorder initialized: rate=%d, channels=%d, loopback=%s",
            self.sample_rate, self.channels, self._has_loopback,
        )

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    @property
    def has_loopback(self) -> bool:
        return self._has_loopback

    # ------------------------------------------------------------------
    # Callbacks
    # ------------------------------------------------------------------

    def _mic_callback(self, indata, frames, time_info, status):
        if status:
            logger.debug("Mic stream status: %s", status)
        self._mic_frames.append(indata.copy())

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def start_recording(self) -> Path:
        with self._lock:
            if self._is_recording:
                raise RuntimeError("Recording already in progress.")

            self._mic_frames = []
            self._sys_frames = []

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._current_file = self.output_dir / f"meeting_{timestamp}.wav"

            # --- Microphone stream (via sounddevice) ---
            self._mic_stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                callback=self._mic_callback,
                dtype="float32",
            )
            self._mic_stream.start()

            self._is_recording = True

            # --- System loopback stream (via soundcard) ---
            if self._has_loopback:
                self._sys_thread = threading.Thread(
                    target=self._loopback_reader, daemon=True
                )
                self._sys_thread.start()

            logger.info("Recording started → %s", self._current_file)
            return self._current_file

    def _loopback_reader(self):
        """Background thread that records system audio via soundcard loopback."""
        try:
            import soundcard as sc

            speaker = sc.default_speaker()
            loopback = sc.get_microphone(speaker.id, include_loopback=True)

            CHUNK_FRAMES = self.sample_rate  # Read 1 second at a time

            with loopback.recorder(
                samplerate=self.sample_rate, channels=[0]
            ) as rec:
                logger.info("Loopback recording started on '%s'.", loopback.name)
                while self._is_recording:
                    try:
                        data = rec.record(numframes=CHUNK_FRAMES)
                        self._sys_frames.append(data.astype(np.float32))
                    except Exception as e:
                        if self._is_recording:
                            logger.warning("Loopback read error: %s", e)
                        break

            logger.info("Loopback recording stopped.")
        except Exception as e:
            logger.warning("Loopback thread failed: %s – mic only.", e)

    def stop_recording(self) -> Optional[Path]:
        with self._lock:
            if not self._is_recording or self._mic_stream is None:
                logger.warning("stop_recording called but not recording.")
                return None

            # Signal threads to stop
            self._is_recording = False

            # Stop microphone
            self._mic_stream.stop()
            self._mic_stream.close()
            self._mic_stream = None

            # Wait for loopback thread
            if self._sys_thread is not None and self._sys_thread.is_alive():
                self._sys_thread.join(timeout=3.0)
            self._sys_thread = None

            if not self._mic_frames:
                logger.warning("No mic frames captured.")
                return None

            # --- Mix mic + system audio ---
            mic_audio = np.concatenate(self._mic_frames, axis=0)  # (N, 1)

            if self._sys_frames:
                sys_audio = np.concatenate(self._sys_frames, axis=0)  # (M, 1)

                # Ensure both are 2D (N, 1)
                if mic_audio.ndim == 1:
                    mic_audio = mic_audio.reshape(-1, 1)
                if sys_audio.ndim == 1:
                    sys_audio = sys_audio.reshape(-1, 1)

                # Downmix system to mono if multi-channel
                if sys_audio.shape[1] > 1:
                    sys_audio = sys_audio.mean(axis=1, keepdims=True)

                # Trim to shorter length
                min_len = min(len(mic_audio), len(sys_audio))
                mixed = (mic_audio[:min_len] + sys_audio[:min_len]) / 2.0

                logger.info(
                    "Mixed mic + system audio (%d samples, %.1f sec).",
                    min_len, min_len / self.sample_rate,
                )
            else:
                mixed = mic_audio
                logger.info(
                    "Mic-only audio (%d samples, %.1f sec).",
                    len(mic_audio), len(mic_audio) / self.sample_rate,
                )

            # Final mono downmix
            if mixed.ndim > 1 and mixed.shape[1] > 1:
                mixed = mixed.mean(axis=1, keepdims=True)

            sf.write(str(self._current_file), mixed, self.sample_rate)
            logger.info("Recording saved: %s", self._current_file)
            return self._current_file
