"""
MemoryLens Chunked Parallel Transcriber.

Splits long audio files into chunks and transcribes them in parallel
using a pool of Whisper workers. This dramatically reduces transcription
time for 30–90 minute meetings.

Pipeline::

    audio file
        ↓
    split_audio_into_chunks(audio_path, chunk_duration)
        ↓
    transcribe_chunks_parallel(chunks, max_workers)
        ↓
    merge_transcripts(chunk_results)
        ↓
    final list[TranscriptSegment]

Usage::

    from memorylens.transcription.chunked_transcriber import transcribe_audio_parallel

    segments = transcribe_audio_parallel("recordings/meeting.wav")
"""

from __future__ import annotations

import os
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from memorylens.config.settings import settings
from memorylens.shared.logging import get_logger
from memorylens.transcription.whisper_engine import TranscriptSegment, WhisperEngine

logger = get_logger("transcription.chunked_transcriber")

# Target format for chunking/Whisper: 16 kHz mono 16-bit PCM
WAV_SAMPLE_RATE = 16000
WAV_CHANNELS = 1


def _convert_to_wav_16k_mono(source_path: Path, dest_path: str) -> None:
    """
    Convert any audio file to 16 kHz mono WAV using PyAV (no system FFmpeg required).
    """
    import av

    with av.open(str(source_path)) as in_container:
        in_stream = in_container.streams.audio[0]
        resampler = av.audio.resampler.AudioResampler(
            format="s16", layout="mono", rate=WAV_SAMPLE_RATE
        )
        with av.open(dest_path, "w", format="wav") as out_container:
            out_stream = out_container.add_stream(
                "pcm_s16le", rate=WAV_SAMPLE_RATE, layout="mono"
            )
            for frame in in_container.decode(in_stream):
                for out_frame in resampler.resample(frame):
                    for packet in out_stream.encode(out_frame):
                        out_container.mux(packet)
            try:
                for out_frame in resampler.resample(None):
                    for packet in out_stream.encode(out_frame):
                        out_container.mux(packet)
            except ValueError:
                pass  # resampler not used (empty or no frames)


# ─────────────────────────────────────────────────────────────────
# Data classes
# ─────────────────────────────────────────────────────────────────

@dataclass
class AudioChunk:
    """Metadata for a single audio chunk."""
    file: str
    start: float
    index: int
    duration: float = 0.0


@dataclass
class ChunkResult:
    """Transcription result for a single chunk."""
    index: int
    start_offset: float
    segments: list[TranscriptSegment] = field(default_factory=list)
    elapsed: float = 0.0
    error: Optional[str] = None


# ─────────────────────────────────────────────────────────────────
# 1. Audio chunking
# ─────────────────────────────────────────────────────────────────

def split_audio_into_chunks(
    audio_path: str | Path,
    chunk_duration_seconds: float = 60.0,
    output_dir: Optional[str] = None,
) -> list[AudioChunk]:
    """
    Split an audio file into equal-sized chunks.

    Each chunk is exported as a temporary WAV file. The caller is
    responsible for cleanup (see ``_cleanup_chunks``).

    Args:
        audio_path: Path to the source audio file.
        chunk_duration_seconds: Duration of each chunk in seconds.
        output_dir: Directory for chunk files. Uses a temp dir if None.

    Returns:
        List of AudioChunk objects with file paths and start offsets.

    Raises:
        FileNotFoundError: If the audio file does not exist.
        wave.Error: If the file is not a valid WAV file.
    """
    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    # Create output directory
    if output_dir is None:
        output_dir = tempfile.mkdtemp(prefix="memorylens_chunks_")
    else:
        os.makedirs(output_dir, exist_ok=True)

    # For recordings (already WAV 16k mono), avoid any conversion dependency.
    # For uploads of other formats (mp3/m4a/etc.), convert via PyAV.
    use_converted_temp = True
    temp_wav_path = os.path.join(output_dir, "temp_full_audio.wav")

    # If the source is already a WAV at our target sample rate and channel
    # count (e.g. recordings created by the built-in recorder), skip any
    # conversion and read it directly.
    should_try_direct = audio_path.suffix.lower() == ".wav"
    if should_try_direct:
        try:
            with wave.open(str(audio_path), "rb") as wf_probe:
                if (
                    wf_probe.getframerate() == WAV_SAMPLE_RATE
                    and wf_probe.getnchannels() == WAV_CHANNELS
                ):
                    temp_wav_path = str(audio_path)
                    use_converted_temp = False
        except wave.Error:
            # Corrupted/unsupported WAV; fall back to conversion.
            pass

    if use_converted_temp:
        logger.info("Converting %s to WAV format for chunking...", audio_path.name)
        try:
            _convert_to_wav_16k_mono(audio_path, temp_wav_path)
        except Exception as e:
            logger.error("Failed to convert audio file to WAV: %s", e)
            raise RuntimeError(f"Audio conversion failed: {e}") from e

    chunks: list[AudioChunk] = []

    with wave.open(temp_wav_path, "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        total_frames = wf.getnframes()
        total_duration = total_frames / sample_rate

        frames_per_chunk = int(chunk_duration_seconds * sample_rate)
        chunk_index = 0
        position = 0

        while position < total_frames:
            # Calculate chunk boundaries
            remaining = total_frames - position
            read_frames = min(frames_per_chunk, remaining)
            start_seconds = position / sample_rate
            chunk_duration = read_frames / sample_rate

            # Read audio data
            wf.setpos(position)
            audio_data = wf.readframes(read_frames)

            # Write chunk file
            chunk_filename = f"chunk_{chunk_index:04d}.wav"
            chunk_path = os.path.join(output_dir, chunk_filename)

            with wave.open(chunk_path, "wb") as out_wf:
                out_wf.setnchannels(n_channels)
                out_wf.setsampwidth(sampwidth)
                out_wf.setframerate(sample_rate)
                out_wf.writeframes(audio_data)

            chunks.append(AudioChunk(
                file=chunk_path,
                start=start_seconds,
                index=chunk_index,
                duration=chunk_duration,
            ))

            position += read_frames
            chunk_index += 1

    # Clean up the large temp wav file (only if we created it)
    if use_converted_temp:
        try:
            os.remove(temp_wav_path)
        except OSError:
            pass

    logger.info(
        "Split %s into %d chunks (%.0fs each, total %.1fs).",
        audio_path.name, len(chunks), chunk_duration_seconds, total_duration,
    )

    return chunks


# ─────────────────────────────────────────────────────────────────
# 2. Parallel transcription
# ─────────────────────────────────────────────────────────────────

def _transcribe_single_chunk(
    chunk: AudioChunk,
    whisper_engine: WhisperEngine,
) -> ChunkResult:
    """
    Transcribe a single audio chunk and adjust timestamps by chunk offset.

    Args:
        chunk: The audio chunk to transcribe.
        whisper_engine: The Whisper engine to use.

    Returns:
        ChunkResult with offset-adjusted segments.
    """
    t0 = time.perf_counter()
    try:
        raw_segments = whisper_engine.transcribe(chunk.file)

        # Adjust timestamps by chunk start offset
        adjusted: list[TranscriptSegment] = []
        for seg in raw_segments:
            adjusted.append(TranscriptSegment(
                start=seg.start + chunk.start,
                end=seg.end + chunk.start,
                text=seg.text,
                speaker=seg.speaker,
            ))

        elapsed = time.perf_counter() - t0
        logger.info(
            "Chunk %d transcribed in %.1fs (%d segments, offset=%.1fs).",
            chunk.index, elapsed, len(adjusted), chunk.start,
        )

        return ChunkResult(
            index=chunk.index,
            start_offset=chunk.start,
            segments=adjusted,
            elapsed=elapsed,
        )

    except Exception as e:
        elapsed = time.perf_counter() - t0
        logger.error(
            "Chunk %d FAILED after %.1fs: %s",
            chunk.index, elapsed, e,
        )
        return ChunkResult(
            index=chunk.index,
            start_offset=chunk.start,
            segments=[],
            elapsed=elapsed,
            error=str(e),
        )


def transcribe_chunks_parallel(
    chunks: list[AudioChunk],
    whisper_engine: Optional[WhisperEngine] = None,
    max_workers: Optional[int] = None,
) -> list[ChunkResult]:
    """
    Transcribe multiple audio chunks in parallel using a thread pool.

    Args:
        chunks: List of AudioChunk objects to transcribe.
        whisper_engine: Whisper engine instance. Created if None.
        max_workers: Max parallel workers. Defaults to CPU core count.

    Returns:
        List of ChunkResult objects (one per chunk), ordered by chunk index.
    """
    if not chunks:
        return []

    if whisper_engine is None:
        whisper_engine = WhisperEngine()

    if max_workers is None:
        max_workers = min(os.cpu_count() or 4, len(chunks))

    logger.info(
        "Starting parallel transcription: %d chunks, %d workers.",
        len(chunks), max_workers,
    )

    results: list[ChunkResult] = []
    t0 = time.perf_counter()

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_transcribe_single_chunk, chunk, whisper_engine): chunk
            for chunk in chunks
        }

        for future in as_completed(futures):
            chunk = futures[future]
            try:
                result = future.result()
                results.append(result)
            except Exception as e:
                logger.error("Unexpected error on chunk %d: %s", chunk.index, e)
                results.append(ChunkResult(
                    index=chunk.index,
                    start_offset=chunk.start,
                    error=str(e),
                ))

    # Sort by chunk index to maintain order
    results.sort(key=lambda r: r.index)

    total_elapsed = time.perf_counter() - t0
    total_segments = sum(len(r.segments) for r in results)
    failed = sum(1 for r in results if r.error)

    logger.info(
        "Parallel transcription complete: %d segments from %d chunks "
        "in %.1fs (%d failed).",
        total_segments, len(chunks), total_elapsed, failed,
    )

    return results


# ─────────────────────────────────────────────────────────────────
# 3. Merge transcript segments
# ─────────────────────────────────────────────────────────────────

def merge_transcripts(chunk_results: list[ChunkResult]) -> list[TranscriptSegment]:
    """
    Combine segments from all chunks into a single sorted transcript.

    Args:
        chunk_results: List of ChunkResult objects.

    Returns:
        Merged list of TranscriptSegments sorted by start time.
    """
    all_segments: list[TranscriptSegment] = []

    for result in chunk_results:
        if result.error:
            logger.error(
                "Chunk %d FAILED: %s", result.index, result.error,
            )
            raise RuntimeError(f"Transcription failed on chunk {result.index}: {result.error}")
        all_segments.extend(result.segments)

    # Sort by start time
    all_segments.sort(key=lambda s: s.start)

    logger.info(
        "Merged %d segments from %d chunks.",
        len(all_segments), len(chunk_results),
    )

    return all_segments


# ─────────────────────────────────────────────────────────────────
# 4. Cleanup
# ─────────────────────────────────────────────────────────────────

def _cleanup_chunks(chunks: list[AudioChunk]) -> None:
    """
    Remove temporary chunk files after transcription.

    Args:
        chunks: List of AudioChunk objects to clean up.
    """
    removed = 0
    dirs_to_remove: set[str] = set()

    for chunk in chunks:
        try:
            if os.path.exists(chunk.file):
                dirs_to_remove.add(os.path.dirname(chunk.file))
                os.remove(chunk.file)
                removed += 1
        except OSError as e:
            logger.warning("Failed to remove chunk file %s: %s", chunk.file, e)

    # Try to remove the chunk directories (only if empty)
    for d in dirs_to_remove:
        try:
            os.rmdir(d)
        except OSError:
            pass  # directory not empty or already removed

    logger.info("Cleaned up %d temporary chunk files.", removed)


# ─────────────────────────────────────────────────────────────────
# 5. High-level API
# ─────────────────────────────────────────────────────────────────

def transcribe_audio_parallel(
    audio_file_path: str | Path,
    chunk_duration_seconds: float = 60.0,
    max_workers: Optional[int] = None,
    whisper_engine: Optional[WhisperEngine] = None,
) -> list[TranscriptSegment]:
    """
    Transcribe a long audio file using chunked parallel processing.

    This is the main entry point. It splits the audio, transcribes
    chunks in parallel, merges the results, and cleans up temp files.

    Args:
        audio_file_path: Path to the audio file.
        chunk_duration_seconds: Duration of each chunk (default 60s).
        max_workers: Number of parallel workers (default = CPU cores).
        whisper_engine: Optional pre-configured WhisperEngine.

    Returns:
        Merged list of TranscriptSegments sorted by start time.

    Example::

        segments = transcribe_audio_parallel(
            "recordings/meeting.wav",
            chunk_duration_seconds=120,
            max_workers=4,
        )
    """
    audio_path = Path(audio_file_path)
    logger.info(
        "Starting chunked parallel transcription: %s (chunk=%ds)",
        audio_path.name, chunk_duration_seconds,
    )

    pipeline_start = time.perf_counter()

    # ── Step 1: Split audio into chunks ───────────────────────────
    chunks = split_audio_into_chunks(
        audio_path=audio_path,
        chunk_duration_seconds=chunk_duration_seconds,
    )

    if not chunks:
        logger.warning("No chunks created — audio file may be empty.")
        return []

    # ── Step 2: Transcribe chunks in parallel ─────────────────────
    chunk_results = []
    try:
        chunk_results = transcribe_chunks_parallel(
            chunks=chunks,
            whisper_engine=whisper_engine,
            max_workers=max_workers,
        )
    except Exception as e:
        logger.error("Parallel transcription failed: %s", e)
        raise
    finally:
        # ── Step 3: Always clean up temp files ────────────────────
        _cleanup_chunks(chunks)

    # ── Step 4: Merge all segments ────────────────────────────────
    merged = merge_transcripts(chunk_results)

    pipeline_elapsed = time.perf_counter() - pipeline_start
    logger.info(
        "Chunked transcription complete: %d segments in %.1fs "
        "(%.1f× speedup potential).",
        len(merged), pipeline_elapsed,
        len(chunks) * 1.0,  # theoretical max speedup = number of chunks
    )

    return merged


# ─────────────────────────────────────────────────────────────────
# 6. Chunked Whisper engine (drop-in replacement)
# ─────────────────────────────────────────────────────────────────

class ChunkedWhisperEngine:
    """
    Drop-in replacement for WhisperEngine that uses chunked parallelism.

    Has the same ``transcribe(audio_path)`` interface so it can be
    injected directly into the MeetingProcessor.

    Usage::

        engine = ChunkedWhisperEngine(chunk_duration=120, max_workers=4)
        segments = engine.transcribe("meeting.wav")
    """

    def __init__(
        self,
        chunk_duration: float = 60.0,
        max_workers: Optional[int] = None,
        model_size: str = settings.whisper_model_size,
        device: str = settings.whisper_device,
        compute_type: str = settings.whisper_compute_type,
    ) -> None:
        """
        Initialize the chunked transcription engine.

        Args:
            chunk_duration: Seconds per chunk (default 60).
            max_workers: Parallel worker count (default = CPU cores).
            model_size: Whisper model size.
            device: Computation device.
            compute_type: Compute type.
        """
        self.chunk_duration = chunk_duration
        self.max_workers = max_workers
        self._whisper = WhisperEngine(
            model_size=model_size,
            device=device,
            compute_type=compute_type,
        )
        logger.info(
            "ChunkedWhisperEngine configured: chunk=%ds, workers=%s, model=%s",
            chunk_duration, max_workers or "auto", model_size,
        )

    def transcribe(
        self,
        audio_path: str | Path,
        language: Optional[str] = None,
    ) -> list[TranscriptSegment]:
        """
        Transcribe an audio file using chunked parallel processing.

        Same interface as ``WhisperEngine.transcribe()`` for drop-in use.

        Args:
            audio_path: Path to the audio file.
            language: Optional language code (unused — passed to engine).

        Returns:
            Merged list of TranscriptSegments.
        """
        return transcribe_audio_parallel(
            audio_file_path=audio_path,
            chunk_duration_seconds=self.chunk_duration,
            max_workers=self.max_workers,
            whisper_engine=self._whisper,
        )

    def load_model(self) -> None:
        """Pre-load the Whisper model."""
        self._whisper.load_model()
