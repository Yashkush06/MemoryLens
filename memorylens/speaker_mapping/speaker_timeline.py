"""
MemoryLens Active Speaker Timeline.

Converts raw speaker change events into a continuous timeline of
speaker ranges with explicit start/end times, and uses that timeline
to assign speakers to transcript segments via timestamp overlap.

Raw events::

    {"speaker": "Rahul",  "timestamp": 1023}
    {"speaker": "Priya",  "timestamp": 1040}
    {"speaker": "Rahul",  "timestamp": 1052}

Built timeline::

    [
      {"speaker": "Rahul",  "start": 1023, "end": 1040},
      {"speaker": "Priya",  "start": 1040, "end": 1052},
      {"speaker": "Rahul",  "start": 1052, "end": inf },
    ]

Usage::

    from memorylens.speaker_mapping.speaker_timeline import SpeakerTimeline

    timeline = SpeakerTimeline()
    timeline.add_event("Rahul", 1023)
    timeline.add_event("Priya", 1040)
    timeline.close(meeting_end=1100)

    labelled = timeline.assign_speakers_to_transcript(segments)
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Optional

from memorylens.shared.logging import get_logger
from memorylens.transcription.whisper_engine import TranscriptSegment

logger = get_logger("speaker_mapping.speaker_timeline")


# ─────────────────────────────────────────────────────────────────
# Data classes
# ─────────────────────────────────────────────────────────────────

@dataclass
class SpeakerRange:
    """A continuous time range during which a speaker was active."""
    speaker: str
    start: float
    end: float  # float('inf') until closed

    @property
    def duration(self) -> float:
        """Duration of this range in seconds."""
        if self.end == float("inf"):
            return 0.0
        return self.end - self.start

    def overlaps(self, seg_start: float, seg_end: float) -> float:
        """
        Calculate the overlap duration between this range and a segment.

        Args:
            seg_start: Segment start time.
            seg_end: Segment end time.

        Returns:
            Overlap in seconds (0.0 if no overlap).
        """
        overlap_start = max(self.start, seg_start)
        overlap_end = min(self.end, seg_end)
        return max(0.0, overlap_end - overlap_start)

    def to_dict(self) -> dict:
        return {
            "speaker": self.speaker,
            "start": self.start,
            "end": self.end if self.end != float("inf") else None,
            "duration": self.duration,
        }


# ─────────────────────────────────────────────────────────────────
# SpeakerTimeline
# ─────────────────────────────────────────────────────────────────

class SpeakerTimeline:
    """
    Builds and manages a continuous speaker timeline from raw events.

    Each event marks the moment a new speaker becomes active. The
    timeline converts these point-in-time events into ranges with
    explicit start and end times.

    The timeline is always sorted by start time.
    """

    def __init__(self) -> None:
        self._events: list[tuple[float, str]] = []   # (timestamp, speaker)
        self._ranges: list[SpeakerRange] = []
        self._is_built: bool = False
        logger.info("SpeakerTimeline initialized.")

    # ─── Ingest events ────────────────────────────────────────────

    def add_event(self, speaker: str, timestamp: float) -> None:
        """
        Record a speaker change event.

        Args:
            speaker: Name of the active speaker.
            timestamp: Seconds from meeting start.
        """
        self._events.append((timestamp, speaker))
        self._is_built = False  # invalidate cached ranges
        logger.debug("Event added: %s at %.2fs", speaker, timestamp)

    def load_events(self, events: list[dict]) -> None:
        """
        Bulk-load speaker events.

        Args:
            events: List of dicts with ``speaker`` and ``timestamp`` keys.
        """
        for ev in events:
            self._events.append((ev["timestamp"], ev["speaker"]))
        self._is_built = False
        logger.info("Loaded %d speaker events.", len(events))

    # ─── Build timeline ───────────────────────────────────────────

    def build(self, meeting_end: Optional[float] = None) -> list[SpeakerRange]:
        """
        Convert raw events into a timeline of speaker ranges.

        Each event marks when a speaker becomes active. The previous
        speaker's range ends when the next speaker starts.

        Args:
            meeting_end: End time of the meeting. If None, the last
                range extends to infinity.

        Returns:
            Sorted list of SpeakerRange objects.
        """
        if not self._events:
            logger.info("No events to build timeline from.")
            self._ranges = []
            self._is_built = True
            return []

        # Sort events by timestamp
        sorted_events = sorted(self._events, key=lambda e: e[0])

        # Deduplicate consecutive same-speaker events
        deduped: list[tuple[float, str]] = [sorted_events[0]]
        for ts, speaker in sorted_events[1:]:
            if speaker != deduped[-1][1]:
                deduped.append((ts, speaker))

        # Build ranges
        ranges: list[SpeakerRange] = []
        for i, (ts, speaker) in enumerate(deduped):
            if i + 1 < len(deduped):
                end = deduped[i + 1][0]
            elif meeting_end is not None:
                end = meeting_end
            else:
                end = float("inf")

            ranges.append(SpeakerRange(speaker=speaker, start=ts, end=end))

        self._ranges = ranges
        self._is_built = True

        total_duration = sum(r.duration for r in ranges)
        logger.info(
            "Timeline built: %d ranges from %d events (%.1fs total).",
            len(ranges), len(self._events), total_duration,
        )

        return list(ranges)

    def close(self, meeting_end: float) -> list[SpeakerRange]:
        """
        Build the timeline with an explicit meeting end time.

        Alias for ``build(meeting_end=meeting_end)`` for clarity.
        """
        return self.build(meeting_end=meeting_end)

    # ─── Query ────────────────────────────────────────────────────

    @property
    def ranges(self) -> list[SpeakerRange]:
        """Get the current timeline ranges (builds if needed)."""
        if not self._is_built:
            self.build()
        return list(self._ranges)

    def get_speaker_at(self, timestamp: float) -> str:
        """
        Get the active speaker at a specific timestamp.

        Args:
            timestamp: Time in seconds from meeting start.

        Returns:
            Speaker name, or 'unknown' if no range covers this time.
        """
        if not self._is_built:
            self.build()

        # Binary search on range start times for efficiency
        starts = [r.start for r in self._ranges]
        idx = bisect.bisect_right(starts, timestamp) - 1

        if idx >= 0 and self._ranges[idx].end > timestamp:
            return self._ranges[idx].speaker

        return "unknown"

    def get_speaker_stats(self) -> dict[str, float]:
        """
        Get total speaking time per speaker.

        Returns:
            Dict mapping speaker name → total seconds.
        """
        if not self._is_built:
            self.build()

        stats: dict[str, float] = {}
        for r in self._ranges:
            dur = r.duration
            stats[r.speaker] = stats.get(r.speaker, 0.0) + dur
        return stats

    # ─── Transcript assignment ────────────────────────────────────

    def assign_speakers_to_transcript(
        self,
        transcript_segments: list[TranscriptSegment],
    ) -> list[TranscriptSegment]:
        """
        Assign speaker names to transcript segments using timestamp overlap.

        For each segment, finds the timeline range with the greatest
        overlap and assigns that speaker. If no range overlaps, the
        segment is assigned 'unknown'.

        Args:
            transcript_segments: Transcript segments to label.

        Returns:
            The same segments with ``.speaker`` fields updated.
        """
        if not self._is_built:
            self.build()

        if not self._ranges:
            logger.info("No timeline ranges — skipping speaker assignment.")
            return transcript_segments

        assigned = 0
        starts = [r.start for r in self._ranges]

        for seg in transcript_segments:
            best_speaker = "unknown"
            best_overlap = 0.0

            # Narrow search window using binary search
            lo = max(0, bisect.bisect_right(starts, seg.start) - 1)
            hi = min(len(self._ranges), bisect.bisect_right(starts, seg.end) + 1)

            for i in range(lo, hi):
                r = self._ranges[i]
                overlap = r.overlaps(seg.start, seg.end)
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_speaker = r.speaker

            if best_speaker != "unknown":
                seg.speaker = best_speaker
                assigned += 1
            elif seg.speaker == "unknown":
                # Try simple point lookup at segment midpoint
                midpoint = (seg.start + seg.end) / 2.0
                fallback = self.get_speaker_at(midpoint)
                if fallback != "unknown":
                    seg.speaker = fallback
                    assigned += 1

        logger.info(
            "Speaker assignment: %d/%d segments assigned from %d timeline ranges.",
            assigned, len(transcript_segments), len(self._ranges),
        )

        return transcript_segments

    # ─── Serialization ────────────────────────────────────────────

    def to_list(self) -> list[dict]:
        """Export the timeline as a list of dicts."""
        if not self._is_built:
            self.build()
        return [r.to_dict() for r in self._ranges]

    # ─── State management ─────────────────────────────────────────

    def clear(self) -> None:
        """Clear all events and ranges."""
        self._events.clear()
        self._ranges.clear()
        self._is_built = False
        logger.info("SpeakerTimeline cleared.")

    @property
    def event_count(self) -> int:
        """Number of raw events."""
        return len(self._events)

    @property
    def range_count(self) -> int:
        """Number of timeline ranges."""
        if not self._is_built:
            self.build()
        return len(self._ranges)
