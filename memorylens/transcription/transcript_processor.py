"""
MemoryLens Transcript Post-Processor.

Cleans, enriches, and formats raw transcript segments for storage and display.

Processing pipeline::

    raw segments
        ↓  remove_filler_words()
        ↓  normalize_timestamps()
        ↓  merge_short_segments()
        ↓  attach_speaker_labels()
        ↓
    clean output segments

Output format::

    {
        "speaker": "Rahul",
        "start": 1023,
        "end": 1030,
        "text": "Aman please finish the security audit by Friday"
    }
"""

from __future__ import annotations

import re
from typing import Optional

from memorylens.shared.logging import get_logger
from memorylens.shared.utils import format_timestamp
from memorylens.transcription.whisper_engine import TranscriptSegment

logger = get_logger("transcription.transcript_processor")


# ─────────────────────────────────────────────────────────────────
# Filler word patterns
# ─────────────────────────────────────────────────────────────────

# Fillers removed entirely
_FILLER_WORDS = {
    "um", "uh", "uhh", "uhm", "umm", "ummm",
    "hmm", "hmmm", "hmmmm",
    "ah", "ahh", "er", "err",
    "like",  # only when standalone filler
    "you know",
    "i mean",
    "sort of",
    "kind of",
    "basically",
}

# Regex: match fillers as whole words/phrases, case-insensitive
_FILLER_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(f) for f in sorted(_FILLER_WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

# Clean up artifacts left after filler removal
_MULTI_SPACE = re.compile(r"\s{2,}")
_LEADING_TRAILING_PUNCT = re.compile(r"^[\s,.\-;:]+|[\s,.\-;:]+$")
_DANGLING_COMMA = re.compile(r",\s*,")


# ─────────────────────────────────────────────────────────────────
# TranscriptProcessor
# ─────────────────────────────────────────────────────────────────

class TranscriptProcessor:
    """
    Post-processes raw transcript segments through a multi-stage
    cleaning and enrichment pipeline.

    Stages:
        1. **Filler removal** — strips filler words (um, uh, hmm, etc.)
        2. **Timestamp normalization** — rounds to consistent precision
        3. **Segment merging** — combines short segments from same speaker
        4. **Speaker labelling** — attaches speaker names from events
        5. **Empty cleanup** — removes segments that became empty after filtering
    """

    def __init__(self) -> None:
        logger.info("TranscriptProcessor initialized.")

    # ─── Full pipeline ────────────────────────────────────────────

    def process(
        self,
        segments: list[TranscriptSegment],
        speaker_events: Optional[list[dict]] = None,
        gap_threshold: float = 1.0,
        min_text_length: int = 2,
        timestamp_precision: int = 2,
    ) -> list[TranscriptSegment]:
        """
        Run the full post-processing pipeline.

        Args:
            segments: Raw transcript segments from Whisper.
            speaker_events: Optional speaker events for labelling.
            gap_threshold: Max gap in seconds to merge across.
            min_text_length: Minimum text length to keep a segment.
            timestamp_precision: Decimal places for timestamp rounding.

        Returns:
            Cleaned, merged, speaker-labelled segments.
        """
        if not segments:
            return []

        count_before = len(segments)
        logger.info("Post-processing pipeline: %d raw segments.", count_before)

        # Stage 1: Remove filler words
        segments = self.remove_filler_words(segments)

        # Stage 2: Normalize timestamps
        segments = self.normalize_timestamps(segments, precision=timestamp_precision)

        # Stage 3: Attach speaker labels (before merge so merge uses correct speakers)
        if speaker_events:
            segments = self.assign_speakers(segments, speaker_events)

        # Stage 4: Merge short segments
        segments = self.merge_short_segments(segments, gap_threshold=gap_threshold)

        # Stage 5: Remove empties
        segments = self.remove_empty_segments(segments, min_length=min_text_length)

        logger.info(
            "Post-processing complete: %d → %d segments.",
            count_before, len(segments),
        )

        return segments

    # ─── Stage 1: Filler removal ──────────────────────────────────

    def remove_filler_words(
        self,
        segments: list[TranscriptSegment],
    ) -> list[TranscriptSegment]:
        """
        Remove filler words from segment text.

        Handles: um, uh, uhh, hmm, er, "you know", "i mean", "sort of",
        "kind of", "basically", etc.

        Args:
            segments: Transcript segments.

        Returns:
            Segments with filler words stripped.
        """
        fillers_removed = 0

        for seg in segments:
            original = seg.text
            cleaned = _FILLER_PATTERN.sub("", original)

            # Clean up leftover punctuation artifacts
            cleaned = _DANGLING_COMMA.sub(",", cleaned)
            cleaned = _MULTI_SPACE.sub(" ", cleaned)
            cleaned = _LEADING_TRAILING_PUNCT.sub("", cleaned)
            cleaned = cleaned.strip()

            if cleaned != original:
                fillers_removed += 1
                seg.text = cleaned

        logger.info("Filler removal: cleaned %d/%d segments.", fillers_removed, len(segments))
        return segments

    # ─── Stage 2: Timestamp normalization ─────────────────────────

    def normalize_timestamps(
        self,
        segments: list[TranscriptSegment],
        precision: int = 2,
        base_offset: float = 0.0,
    ) -> list[TranscriptSegment]:
        """
        Normalize timestamps to consistent precision and fix overlaps.

        Args:
            segments: Transcript segments.
            precision: Decimal places to round to (default 2).
            base_offset: Offset to add to all timestamps (default 0).

        Returns:
            Segments with normalized timestamps.
        """
        for seg in segments:
            seg.start = round(seg.start + base_offset, precision)
            seg.end = round(seg.end + base_offset, precision)

            # Ensure end > start
            if seg.end <= seg.start:
                seg.end = seg.start + 0.1

        # Fix overlapping timestamps between consecutive segments
        for i in range(1, len(segments)):
            if segments[i].start < segments[i - 1].end:
                segments[i].start = segments[i - 1].end

        logger.info(
            "Timestamps normalized: %d segments (precision=%d, offset=%.2f).",
            len(segments), precision, base_offset,
        )
        return segments

    # ─── Stage 3: Segment merging ─────────────────────────────────

    def merge_short_segments(
        self,
        segments: list[TranscriptSegment],
        gap_threshold: float = 1.0,
        max_merged_duration: float = 30.0,
    ) -> list[TranscriptSegment]:
        """
        Merge short segments from the same speaker that are close together.

        Args:
            segments: Transcript segments.
            gap_threshold: Max gap in seconds to merge across.
            max_merged_duration: Don't merge if result would exceed this duration.

        Returns:
            Merged segment list.
        """
        if not segments:
            return []

        merged: list[TranscriptSegment] = [
            TranscriptSegment(
                start=segments[0].start,
                end=segments[0].end,
                text=segments[0].text,
                speaker=segments[0].speaker,
            )
        ]

        for seg in segments[1:]:
            prev = merged[-1]
            gap = seg.start - prev.end
            merged_duration = seg.end - prev.start

            if (
                gap <= gap_threshold
                and seg.speaker == prev.speaker
                and merged_duration <= max_merged_duration
            ):
                prev.end = seg.end
                prev.text = f"{prev.text} {seg.text}"
            else:
                merged.append(TranscriptSegment(
                    start=seg.start,
                    end=seg.end,
                    text=seg.text,
                    speaker=seg.speaker,
                ))

        logger.info("Merged %d → %d segments.", len(segments), len(merged))
        return merged

    # ─── Stage 4: Speaker assignment ──────────────────────────────

    def assign_speakers(
        self,
        segments: list[TranscriptSegment],
        speaker_events: list[dict],
    ) -> list[TranscriptSegment]:
        """
        Assign speaker labels to segments using timestamped events.

        For each segment, finds the most recent speaker event at or before
        the segment's start time.

        Args:
            segments: Transcript segments with unknown speakers.
            speaker_events: List of dicts with ``timestamp`` and ``speaker``.

        Returns:
            Segments with speaker fields populated.
        """
        if not speaker_events:
            return segments

        sorted_events = sorted(speaker_events, key=lambda e: e["timestamp"])

        for seg in segments:
            current_speaker = "unknown"
            for event in sorted_events:
                if event["timestamp"] <= seg.start:
                    current_speaker = event["speaker"]
                else:
                    break
            seg.speaker = current_speaker

        logger.info("Assigned speakers to %d segments.", len(segments))
        return segments

    # ─── Stage 5: Empty cleanup ───────────────────────────────────

    def remove_empty_segments(
        self,
        segments: list[TranscriptSegment],
        min_length: int = 2,
    ) -> list[TranscriptSegment]:
        """
        Remove segments with empty or too-short text.

        Args:
            segments: Transcript segments.
            min_length: Minimum character count to keep.

        Returns:
            Filtered segment list.
        """
        before = len(segments)
        filtered = [s for s in segments if len(s.text.strip()) >= min_length]
        removed = before - len(filtered)

        if removed:
            logger.info("Removed %d empty/short segments.", removed)

        return filtered

    # ─── Output formatting ────────────────────────────────────────

    def format_transcript(self, segments: list[TranscriptSegment]) -> str:
        """
        Format segments into a human-readable transcript string.

        Args:
            segments: Processed transcript segments.

        Returns:
            Formatted transcript text.
        """
        lines: list[str] = []
        for seg in segments:
            timestamp = format_timestamp(seg.start)
            lines.append(f"{timestamp} {seg.speaker}: {seg.text}")
        return "\n".join(lines)

    def to_dicts(self, segments: list[TranscriptSegment]) -> list[dict]:
        """
        Convert segments to the output dict format.

        Output::

            {
                "speaker": "Rahul",
                "start": 1023,
                "end": 1030,
                "text": "Aman please finish the security audit by Friday"
            }
        """
        return [
            {
                "speaker": seg.speaker,
                "start": seg.start,
                "end": seg.end,
                "text": seg.text,
            }
            for seg in segments
        ]
