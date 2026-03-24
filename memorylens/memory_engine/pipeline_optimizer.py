"""
MemoryLens Pipeline Optimizer.

Performance optimizations for processing long meetings (30–90 minutes):

1. **Chunked transcription** — already handled by ``ChunkedWhisperEngine``
2. **Parallel segment processing** — task extraction + filler removal in parallel
3. **Speaker mapping cache** — avoids redundant lookups for repeated speakers
4. **Batch database writes** — single transaction for all results

Usage::

    from memorylens.memory_engine.pipeline_optimizer import PipelineOptimizer

    optimizer = PipelineOptimizer()

    # Parallel post-processing
    segments = optimizer.parallel_post_process(raw_segments, speaker_events)

    # Cached speaker resolution
    speaker = optimizer.resolve_speaker_cached("Rahul")
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from threading import Lock
from typing import Optional

from memorylens.shared.logging import get_logger
from memorylens.transcription.whisper_engine import TranscriptSegment

logger = get_logger("memory_engine.pipeline_optimizer")


# ─────────────────────────────────────────────────────────────────
# Performance metrics
# ─────────────────────────────────────────────────────────────────

class PipelineMetrics:
    """Tracks performance metrics for the processing pipeline."""

    def __init__(self) -> None:
        self._timings: dict[str, float] = {}
        self._counts: dict[str, int] = {}
        self._cache_stats: dict[str, dict[str, int]] = {}

    def record_time(self, stage: str, elapsed: float) -> None:
        self._timings[stage] = elapsed

    def record_count(self, name: str, count: int) -> None:
        self._counts[name] = count

    def record_cache(self, cache_name: str, hits: int, misses: int) -> None:
        self._cache_stats[cache_name] = {"hits": hits, "misses": misses}

    def summary(self) -> dict:
        total = sum(self._timings.values())
        return {
            "timings": self._timings,
            "total_time": round(total, 3),
            "counts": self._counts,
            "cache_stats": self._cache_stats,
        }


# ─────────────────────────────────────────────────────────────────
# Speaker mapping cache
# ─────────────────────────────────────────────────────────────────

class SpeakerMappingCache:
    """
    Thread-safe cache for speaker mapping results.

    Avoids redundant timestamp lookups when multiple segments map
    to the same speaker. Uses a two-level cache:

    1. **Timestamp → speaker** — caches the binary search result for
       a given timestamp (quantized to 0.5s buckets).
    2. **Label → name** — caches the diarization label resolution.
    """

    def __init__(self, bucket_size: float = 0.5) -> None:
        self._timestamp_cache: dict[float, str] = {}
        self._label_cache: dict[str, str] = {}
        self._lock = Lock()
        self._bucket = bucket_size
        self._hits = 0
        self._misses = 0
        logger.info("SpeakerMappingCache initialized (bucket=%.1fs).", bucket_size)

    def _quantize(self, timestamp: float) -> float:
        """Quantize a timestamp to the nearest bucket."""
        return round(timestamp / self._bucket) * self._bucket

    def get_speaker_at(self, timestamp: float) -> Optional[str]:
        """
        Look up a cached speaker for a timestamp.

        Returns None on cache miss.
        """
        key = self._quantize(timestamp)
        with self._lock:
            if key in self._timestamp_cache:
                self._hits += 1
                return self._timestamp_cache[key]
            self._misses += 1
            return None

    def set_speaker_at(self, timestamp: float, speaker: str) -> None:
        """Cache a speaker assignment for a timestamp."""
        key = self._quantize(timestamp)
        with self._lock:
            self._timestamp_cache[key] = speaker

    def get_label(self, label: str) -> Optional[str]:
        """Look up a cached label → name resolution."""
        with self._lock:
            return self._label_cache.get(label)

    def set_label(self, label: str, name: str) -> None:
        """Cache a label → name resolution."""
        with self._lock:
            self._label_cache[label] = name

    @property
    def stats(self) -> dict[str, int]:
        return {"hits": self._hits, "misses": self._misses, "size": len(self._timestamp_cache)}

    def clear(self) -> None:
        with self._lock:
            self._timestamp_cache.clear()
            self._label_cache.clear()
            self._hits = 0
            self._misses = 0


# ─────────────────────────────────────────────────────────────────
# Parallel segment processing
# ─────────────────────────────────────────────────────────────────

def _process_segment_batch(
    segments: list[TranscriptSegment],
    remove_fillers: bool = True,
) -> list[TranscriptSegment]:
    """
    Process a batch of segments: filler removal + text cleanup.

    This is the unit of work for parallel processing.
    """
    import re

    _FILLER_PATTERN = re.compile(
        r"\b(?:you know|i mean|sort of|kind of|basically|"
        r"ummm|umm|um|uhh|uh|uhm|hmmm|hmm|ahh|ah|err|er)\b",
        re.IGNORECASE,
    )
    _MULTI_SPACE = re.compile(r"\s{2,}")

    processed = []
    for seg in segments:
        text = seg.text
        if remove_fillers:
            text = _FILLER_PATTERN.sub("", text)
            text = _MULTI_SPACE.sub(" ", text).strip()

        if len(text) >= 2:
            seg.text = text
            processed.append(seg)

    return processed


def parallel_process_segments(
    segments: list[TranscriptSegment],
    batch_size: int = 100,
    max_workers: int = 4,
) -> list[TranscriptSegment]:
    """
    Process transcript segments in parallel batches.

    Splits segments into batches and cleans them concurrently.
    Useful for transcripts with 500+ segments.

    Args:
        segments: Raw transcript segments.
        batch_size: Segments per batch.
        max_workers: Thread pool size.

    Returns:
        Cleaned segments, preserving order.
    """
    if len(segments) <= batch_size:
        return _process_segment_batch(segments)

    batches = [
        segments[i:i + batch_size]
        for i in range(0, len(segments), batch_size)
    ]

    logger.info(
        "Parallel segment processing: %d segments → %d batches (workers=%d).",
        len(segments), len(batches), max_workers,
    )

    start = time.perf_counter()
    results: list[tuple[int, list[TranscriptSegment]]] = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_process_segment_batch, batch): idx
            for idx, batch in enumerate(batches)
        }

        for future in as_completed(futures):
            idx = futures[future]
            try:
                batch_result = future.result()
                results.append((idx, batch_result))
            except Exception as e:
                logger.error("Batch %d failed: %s", idx, e)
                results.append((idx, batches[idx]))  # fallback to unprocessed

    # Reassemble in order
    results.sort(key=lambda x: x[0])
    merged = []
    for _, batch_segs in results:
        merged.extend(batch_segs)

    elapsed = time.perf_counter() - start
    logger.info(
        "Parallel processing: %d → %d segments in %.2fs.",
        len(segments), len(merged), elapsed,
    )

    return merged


# ─────────────────────────────────────────────────────────────────
# PipelineOptimizer
# ─────────────────────────────────────────────────────────────────

class PipelineOptimizer:
    """
    Orchestrates pipeline optimizations for long meetings.

    Combines:
    - Speaker mapping cache (avoids redundant lookups)
    - Parallel segment post-processing (filler removal in batches)
    - Smart chunking thresholds (auto-tune chunk size by duration)
    - Performance metrics tracking
    """

    # Auto-enable chunking above this audio duration (seconds)
    CHUNK_THRESHOLD: float = 300.0  # 5 minutes

    # Parallel processing thresholds
    PARALLEL_SEGMENT_THRESHOLD: int = 200

    def __init__(self) -> None:
        self.speaker_cache = SpeakerMappingCache()
        self.metrics = PipelineMetrics()
        logger.info("PipelineOptimizer initialized.")

    def should_use_chunked_transcription(self, audio_duration: float) -> bool:
        """
        Decide whether to use chunked transcription based on audio duration.

        Args:
            audio_duration: Duration in seconds.

        Returns:
            True if chunked transcription should be used.
        """
        return audio_duration > self.CHUNK_THRESHOLD

    def recommend_chunk_config(self, audio_duration: float) -> dict:
        """
        Recommend optimal chunk and worker configuration.

        Args:
            audio_duration: Duration in seconds.

        Returns:
            Dict with ``chunk_duration``, ``max_workers``, ``estimated_time``.
        """
        import os

        cpu_count = os.cpu_count() or 4

        if audio_duration <= 300:
            # < 5 min: single pass
            return {
                "use_chunked": False,
                "chunk_duration": int(audio_duration),
                "max_workers": 1,
                "estimated_chunks": 1,
            }
        elif audio_duration <= 1800:
            # 5–30 min: 60s chunks
            chunk_dur = 60
            n_chunks = int(audio_duration / chunk_dur) + 1
            workers = min(n_chunks, cpu_count, 4)
            return {
                "use_chunked": True,
                "chunk_duration": chunk_dur,
                "max_workers": workers,
                "estimated_chunks": n_chunks,
            }
        else:
            # 30+ min: 120s chunks, max workers
            chunk_dur = 120
            n_chunks = int(audio_duration / chunk_dur) + 1
            workers = min(n_chunks, cpu_count, 8)
            return {
                "use_chunked": True,
                "chunk_duration": chunk_dur,
                "max_workers": workers,
                "estimated_chunks": n_chunks,
            }

    def parallel_post_process(
        self,
        segments: list[TranscriptSegment],
        batch_size: int = 100,
        max_workers: int = 4,
    ) -> list[TranscriptSegment]:
        """
        Post-process segments in parallel if above threshold.

        Args:
            segments: Raw transcript segments.
            batch_size: Segments per parallel batch.
            max_workers: Thread pool size.

        Returns:
            Cleaned segments.
        """
        start = time.perf_counter()

        if len(segments) >= self.PARALLEL_SEGMENT_THRESHOLD:
            result = parallel_process_segments(segments, batch_size, max_workers)
        else:
            result = _process_segment_batch(segments)

        elapsed = time.perf_counter() - start
        self.metrics.record_time("post_processing", elapsed)
        self.metrics.record_count("segments_in", len(segments))
        self.metrics.record_count("segments_out", len(result))

        return result

    def cached_speaker_lookup(
        self,
        segments: list[TranscriptSegment],
        speaker_events: list[dict],
    ) -> list[TranscriptSegment]:
        """
        Assign speakers using the cache for repeated lookups.

        Falls back to the standard bisect-based lookup on cache miss
        and populates the cache for future hits.

        Args:
            segments: Transcript segments to label.
            speaker_events: Sorted list of speaker events.

        Returns:
            Segments with speaker fields populated.
        """
        import bisect

        if not speaker_events:
            return segments

        sorted_events = sorted(speaker_events, key=lambda e: e["timestamp"])
        event_times = [e["timestamp"] for e in sorted_events]
        event_speakers = [e["speaker"] for e in sorted_events]

        start = time.perf_counter()

        for seg in segments:
            midpoint = (seg.start + seg.end) / 2.0

            # Try cache first
            cached = self.speaker_cache.get_speaker_at(midpoint)
            if cached is not None:
                seg.speaker = cached
                continue

            # Binary search fallback
            idx = bisect.bisect_right(event_times, midpoint) - 1
            if idx >= 0:
                speaker = event_speakers[idx]
                seg.speaker = speaker
                self.speaker_cache.set_speaker_at(midpoint, speaker)
            else:
                seg.speaker = "unknown"

        elapsed = time.perf_counter() - start
        self.metrics.record_time("speaker_mapping", elapsed)
        self.metrics.record_cache(
            "speaker_cache",
            self.speaker_cache.stats["hits"],
            self.speaker_cache.stats["misses"],
        )

        logger.info(
            "Cached speaker mapping: %d segments (cache: %d hits, %d misses).",
            len(segments),
            self.speaker_cache.stats["hits"],
            self.speaker_cache.stats["misses"],
        )

        return segments

    def get_metrics(self) -> dict:
        """Get performance metrics summary."""
        return self.metrics.summary()

    def reset(self) -> None:
        """Reset cache and metrics for a new meeting."""
        self.speaker_cache.clear()
        self.metrics = PipelineMetrics()
        logger.info("PipelineOptimizer reset.")
