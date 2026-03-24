"""
MemoryLens Speaker Mapping Engine.

Unified engine that combines **three signals** to assign speaker names
to transcript segments:

1. **Active speaker events** from the browser extension  (highest priority)
2. **Diarization labels** from the SpeakerSplitter       (fallback)
3. **Anchoring phrases** from transcript text             (refinement layer)

Priority chain
--------------
::

    Active speaker events available?
      ├─ YES → Assign names from timestamped extension events
      └─ NO  → Assign labels from diarization (SPEAKER_0, SPEAKER_1, …)
                   ↓
    Anchoring pass (always runs on top of either signal)
      "Hi, I'm Rahul" → SPEAKER_0 becomes Rahul

Example
-------
::

    Input:
        SPEAKER_1: "please finish the audit"
        Active speaker event at t=18.0 → Rahul

    Output:
        Rahul: "please finish the audit"
"""

from __future__ import annotations

import bisect
from typing import Optional

from memorylens.diarization.speaker_splitter import DiarizedSegment, SpeakerSplitter
from memorylens.shared.logging import get_logger
from memorylens.speaker_mapping.active_speaker_mapper import ActiveSpeakerMapper
from memorylens.speaker_mapping.anchoring_engine import AnchoringEngine
from memorylens.transcription.whisper_engine import TranscriptSegment

logger = get_logger("speaker_mapping.engine")


# ─────────────────────────────────────────────────────────────────
# SpeakerMappingEngine
# ─────────────────────────────────────────────────────────────────

class SpeakerMappingEngine:
    """
    Combines active-speaker events, diarization, and anchoring to
    assign real speaker names to transcript segments.

    Usage::

        engine = SpeakerMappingEngine()

        # Feed active-speaker events (from the browser extension)
        engine.add_speaker_event("Rahul", timestamp=0.0)
        engine.add_speaker_event("Priya", timestamp=12.5)

        # Map transcript segments
        labelled = engine.map_speakers(raw_segments, audio_path="meeting.wav")

        # Each segment now has .speaker set to a real name
    """

    def __init__(
        self,
        active_mapper: Optional[ActiveSpeakerMapper] = None,
        speaker_splitter: Optional[SpeakerSplitter] = None,
        anchoring_engine: Optional[AnchoringEngine] = None,
    ) -> None:
        """
        Args:
            active_mapper: Mapper for browser extension events.
            speaker_splitter: Diarization engine (placeholder by default).
            anchoring_engine: Self-identification phrase detector.
        """
        self._active_mapper = active_mapper or ActiveSpeakerMapper()
        self._splitter = speaker_splitter or SpeakerSplitter()
        self._anchoring = anchoring_engine or AnchoringEngine()

        # Mapping from generic labels → resolved names (built during processing)
        self._label_map: dict[str, str] = {}

        logger.info("SpeakerMappingEngine initialized.")

    # ─── Public: ingest events ────────────────────────────────────

    def add_speaker_event(self, speaker: str, timestamp: float) -> None:
        """
        Record an active-speaker event from the browser extension.

        Args:
            speaker: Display name of the active speaker.
            timestamp: Seconds from meeting start.
        """
        self._active_mapper.add_event(speaker, timestamp)

    def load_events(self, events: list[dict]) -> None:
        """
        Bulk-load speaker events.

        Args:
            events: List of dicts with ``speaker`` (str) and ``timestamp`` (float).
        """
        for ev in events:
            self._active_mapper.add_event(ev["speaker"], ev["timestamp"])
        logger.info("Loaded %d active-speaker events.", len(events))

    # ─── Public: map speakers ─────────────────────────────────────

    def map_speakers(
        self,
        segments: list[TranscriptSegment],
        audio_path: Optional[str] = None,
    ) -> list[TranscriptSegment]:
        """
        Assign speaker names to transcript segments using all available signals.

        Processing order:
            1. Active speaker events (if available)
            2. Diarization fallback (if no events)
            3. Anchoring pass (always — resolves generic labels to real names)

        Args:
            segments: Raw transcript segments from Whisper (speakers are 'unknown').
            audio_path: Path to the audio file (needed for diarization).

        Returns:
            The same segment list with ``.speaker`` fields populated.
        """
        if not segments:
            logger.info("No segments to map.")
            return segments

        # Reset label map for this run
        self._label_map.clear()
        self._anchoring.clear()

        has_events = self._active_mapper.event_count > 0

        # ── Signal 1: Active speaker events ───────────────────────
        if has_events:
            logger.info(
                "Signal 1 — Active speaker: mapping %d events to %d segments.",
                self._active_mapper.event_count, len(segments),
            )
            self._assign_from_active_events(segments)
        else:
            # ── Signal 2: Diarization fallback ────────────────────
            logger.info(
                "Signal 1 — Active speaker: no events available. "
                "Falling back to diarization."
            )
            self._assign_from_diarization(segments, audio_path)

        # ── Signal 3: Anchoring (always) ──────────────────────────
        anchored = self._apply_anchoring(segments)
        logger.info(
            "Signal 3 — Anchoring: resolved %d label(s) to real names.", anchored,
        )

        # ── Propagate label map to remaining unknowns ─────────────
        propagated = self._propagate_label_map(segments)
        if propagated:
            logger.info("Propagated %d label → name mappings.", propagated)

        # ── Summary ───────────────────────────────────────────────
        speaker_set = sorted(set(s.speaker for s in segments))
        unknown_count = sum(1 for s in segments if s.speaker == "unknown")
        logger.info(
            "Speaker mapping complete: %d segments, %d unique speakers %s, "
            "%d still unknown.",
            len(segments), len(speaker_set), speaker_set, unknown_count,
        )

        return segments

    # ─── Signal 1: Active speaker events ──────────────────────────

    def _assign_from_active_events(
        self,
        segments: list[TranscriptSegment],
    ) -> None:
        """
        Assign speakers using timestamped active-speaker events.

        Uses binary search for efficient lookup — the event list is sorted.

        For each segment, finds the most recent event at or before the
        segment's midpoint timestamp.
        """
        events = self._active_mapper.get_events()
        if not events:
            return

        # Pre-sort by timestamp
        events.sort(key=lambda e: e["timestamp"])
        timestamps = [e["timestamp"] for e in events]

        for seg in segments:
            # Use segment midpoint for more accurate matching
            midpoint = (seg.start + seg.end) / 2.0
            idx = bisect.bisect_right(timestamps, midpoint) - 1

            if idx >= 0:
                seg.speaker = events[idx]["speaker"]
            else:
                seg.speaker = "unknown"

        logger.info("Assigned speakers from %d active events.", len(events))

    # ─── Signal 2: Diarization ────────────────────────────────────

    def _assign_from_diarization(
        self,
        segments: list[TranscriptSegment],
        audio_path: Optional[str],
    ) -> None:
        """
        Assign speakers using diarization labels.

        Finds the diarization segment with the most time overlap for each
        transcript segment.
        """
        if not audio_path:
            logger.info("No audio path provided — skipping diarization.")
            return

        diarized: list[DiarizedSegment] = self._splitter.diarize(audio_path)
        if not diarized:
            logger.info("Diarization returned no segments.")
            return

        for seg in segments:
            best_label = "unknown"
            best_overlap = 0.0

            for d in diarized:
                # Calculate time overlap
                overlap_start = max(seg.start, d.start)
                overlap_end = min(seg.end, d.end)
                overlap = max(0.0, overlap_end - overlap_start)

                if overlap > best_overlap:
                    best_overlap = overlap
                    best_label = d.speaker_label

            seg.speaker = best_label

        logger.info(
            "Assigned speakers from diarization: %d diarized segments → %d transcript segments.",
            len(diarized), len(segments),
        )

    # ─── Signal 3: Anchoring ─────────────────────────────────────

    def _apply_anchoring(
        self,
        segments: list[TranscriptSegment],
    ) -> int:
        """
        Scan segments for self-identification phrases and resolve
        generic labels (SPEAKER_0, etc.) to real names.

        Returns the number of labels resolved.
        """
        resolved_count = 0

        for seg in segments:
            detected_name = self._anchoring.detect_anchors(seg.text, seg.speaker)
            if detected_name:
                # Record mapping
                if seg.speaker != detected_name:
                    self._label_map[seg.speaker] = detected_name

                # Replace generic labels immediately
                if self._is_generic_label(seg.speaker):
                    seg.speaker = detected_name
                    resolved_count += 1

        return resolved_count

    # ─── Propagation ──────────────────────────────────────────────

    def _propagate_label_map(
        self,
        segments: list[TranscriptSegment],
    ) -> int:
        """
        Apply the label → name mapping to all segments.

        When anchoring detects "Hi, I'm Rahul" on one SPEAKER_0 segment,
        this method propagates the mapping to ALL other SPEAKER_0 segments.

        Returns the number of segments updated.
        """
        if not self._label_map:
            return 0

        count = 0
        for seg in segments:
            if seg.speaker in self._label_map:
                seg.speaker = self._label_map[seg.speaker]
                count += 1

        return count

    # ─── Helpers ──────────────────────────────────────────────────

    @staticmethod
    def _is_generic_label(speaker: str) -> bool:
        """Check if a speaker name is a generic diarization label."""
        if speaker == "unknown":
            return True
        if speaker.startswith("SPEAKER_"):
            return True
        if speaker.startswith("speaker_"):
            return True
        return False

    def get_label_map(self) -> dict[str, str]:
        """Return the current label → name mapping."""
        return dict(self._label_map)

    def reset(self) -> None:
        """Reset all state for a new meeting."""
        self._active_mapper.clear()
        self._anchoring.clear()
        self._label_map.clear()
        logger.info("SpeakerMappingEngine reset.")
