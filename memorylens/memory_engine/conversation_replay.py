"""
MemoryLens Conversation Replay.

Retrieves transcript segments and extracts audio snippets for a given
moment in a meeting, enabling users to replay exactly what was said.

Usage::

    from memorylens.memory_engine.conversation_replay import (
        ConversationReplay, get_conversation_moment,
    )

    # Via class (with injected db)
    replay = ConversationReplay(db_manager)
    moment = replay.get_moment(meeting_id=1, timestamp=42.0)
    print(moment["segment"]["speaker"], "said:", moment["segment"]["text"])

    # Standalone convenience
    moment = get_conversation_moment(meeting_id=1, timestamp=42.0)
"""

from __future__ import annotations

import os
import wave
from pathlib import Path
from typing import Optional

from memorylens.database.db_manager import DatabaseManager
from memorylens.shared.logging import get_logger
from memorylens.shared.utils import format_timestamp

logger = get_logger("memory_engine.conversation_replay")


# ─────────────────────────────────────────────────────────────────
# Audio snippet extraction
# ─────────────────────────────────────────────────────────────────

def _extract_audio_snippet(
    audio_path: str,
    start: float,
    end: float,
    output_dir: Optional[str] = None,
    padding: float = 0.5,
) -> Optional[str]:
    """
    Extract a time-range snippet from a WAV file.

    Args:
        audio_path: Path to the full meeting audio file.
        start: Start time in seconds.
        end: End time in seconds.
        output_dir: Directory to store the snippet. Defaults to same dir as source.
        padding: Extra seconds of audio before/after the range for context.

    Returns:
        Path to the extracted snippet WAV file, or None if extraction fails.
    """
    source = Path(audio_path)
    if not source.exists():
        logger.warning("Audio file not found for snippet extraction: %s", audio_path)
        return None

    try:
        with wave.open(str(source), "rb") as wf:
            sample_rate = wf.getframerate()
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            total_frames = wf.getnframes()
            total_duration = total_frames / sample_rate

            # Apply padding and clamp
            padded_start = max(0.0, start - padding)
            padded_end = min(total_duration, end + padding)

            start_frame = int(padded_start * sample_rate)
            end_frame = int(padded_end * sample_rate)
            frame_count = end_frame - start_frame

            if frame_count <= 0:
                logger.warning("Invalid frame range for snippet: %d → %d", start_frame, end_frame)
                return None

            # Seek and read
            wf.setpos(start_frame)
            audio_data = wf.readframes(frame_count)

        # Write snippet
        out_dir = Path(output_dir) if output_dir else source.parent / "snippets"
        out_dir.mkdir(parents=True, exist_ok=True)

        snippet_name = f"snippet_{padded_start:.1f}_{padded_end:.1f}.wav"
        snippet_path = out_dir / snippet_name

        with wave.open(str(snippet_path), "wb") as out_wf:
            out_wf.setnchannels(n_channels)
            out_wf.setsampwidth(sampwidth)
            out_wf.setframerate(sample_rate)
            out_wf.writeframes(audio_data)

        logger.info(
            "Extracted audio snippet: %.1fs → %.1fs (%s)",
            padded_start, padded_end, snippet_path.name,
        )
        return str(snippet_path)

    except wave.Error as e:
        logger.error("Failed to extract audio snippet (wave error): %s", e)
        return None
    except Exception as e:
        logger.error("Failed to extract audio snippet: %s", e)
        return None


# ─────────────────────────────────────────────────────────────────
# ConversationReplay
# ─────────────────────────────────────────────────────────────────

class ConversationReplay:
    """
    Retrieves transcript segments and audio snippets for a given
    moment in a meeting.

    This powers the "replay" feature — click on a timestamp in the
    transcript to hear exactly what was said.
    """

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager
        logger.info("ConversationReplay initialized.")

    def get_moment(
        self,
        meeting_id: int,
        timestamp: float,
        context_window: float = 5.0,
        extract_audio: bool = True,
    ) -> dict:
        """
        Return the transcript segment and optional audio snippet at a timestamp.

        Args:
            meeting_id: The meeting to look up.
            timestamp: The target time in seconds from meeting start.
            context_window: Seconds of surrounding context to include.
            extract_audio: Whether to extract an audio snippet file.

        Returns:
            Dictionary with:
            - ``segment``: The matching segment (speaker, text, start, end)
            - ``context``: Surrounding segments within the context window
            - ``audio_snippet``: Path to extracted audio file (or None)
            - ``meeting_id``: The meeting ID
            - ``timestamp``: The requested timestamp

        Raises:
            ValueError: If meeting not found or has no segments.
        """
        logger.info("get_moment: meeting=%d, timestamp=%.2fs", meeting_id, timestamp)

        # ── Fetch meeting metadata ────────────────────────────────
        meeting = self.db.get_meeting(meeting_id)
        if meeting is None:
            raise ValueError(f"Meeting id={meeting_id} not found.")

        # ── Fetch all segments for this meeting ───────────────────
        segments = self._get_meeting_segments(meeting_id)
        if not segments:
            raise ValueError(f"Meeting id={meeting_id} has no transcript segments.")

        # ── Find the segment at the target timestamp ──────────────
        target_segment = self._find_segment_at(segments, timestamp)

        # ── Gather context window ─────────────────────────────────
        context_start = max(0.0, timestamp - context_window)
        context_end = timestamp + context_window
        context_segments = [
            s for s in segments
            if s["timestamp_start"] <= context_end
            and s["timestamp_end"] >= context_start
            and s != target_segment
        ]

        # ── Extract audio snippet ─────────────────────────────────
        audio_snippet_path = None
        if extract_audio and meeting.audio_path:
            snippet_start = target_segment["timestamp_start"]
            snippet_end = target_segment["timestamp_end"]
            audio_snippet_path = _extract_audio_snippet(
                audio_path=meeting.audio_path,
                start=snippet_start,
                end=snippet_end,
            )

        logger.info(
            "Moment found: [%s → %s] %s: \"%s\" (%d context segments)",
            format_timestamp(target_segment["timestamp_start"]),
            format_timestamp(target_segment["timestamp_end"]),
            target_segment["speaker"],
            target_segment["text"][:60],
            len(context_segments),
        )

        return {
            "segment": target_segment,
            "context": context_segments,
            "audio_snippet": audio_snippet_path,
            "meeting_id": meeting_id,
            "timestamp": timestamp,
        }

    def get_full_transcript(self, meeting_id: int) -> list[dict]:
        """
        Return the full transcript for a meeting, ordered by timestamp.

        Args:
            meeting_id: The meeting to look up.

        Returns:
            List of segment dicts with timestamp, speaker, text.
        """
        segments = self._get_meeting_segments(meeting_id)
        logger.info("Full transcript: meeting=%d, %d segments.", meeting_id, len(segments))
        return segments

    def get_speaker_segments(self, meeting_id: int, speaker: str) -> list[dict]:
        """
        Return all segments by a specific speaker in a meeting.

        Args:
            meeting_id: The meeting to look up.
            speaker: Speaker name to filter by.

        Returns:
            List of matching segment dicts.
        """
        segments = self._get_meeting_segments(meeting_id)
        speaker_segs = [
            s for s in segments
            if s["speaker"].lower() == speaker.lower()
        ]
        logger.info(
            "Speaker segments: meeting=%d, speaker='%s', count=%d.",
            meeting_id, speaker, len(speaker_segs),
        )
        return speaker_segs

    # ─── Private helpers ──────────────────────────────────────────

    def _get_meeting_segments(self, meeting_id: int) -> list[dict]:
        """Fetch and format all segments for a meeting."""
        with self.db.get_session() as session:
            from memorylens.database.models import ConversationSegment

            db_segments = (
                session.query(ConversationSegment)
                .filter(ConversationSegment.meeting_id == meeting_id)
                .order_by(ConversationSegment.timestamp_start)
                .all()
            )

            return [
                {
                    "id": seg.id,
                    "timestamp_start": seg.timestamp_start,
                    "timestamp_end": seg.timestamp_end,
                    "speaker": seg.speaker,
                    "text": seg.text,
                }
                for seg in db_segments
            ]

    @staticmethod
    def _find_segment_at(segments: list[dict], timestamp: float) -> dict:
        """
        Find the segment that contains or is closest to the given timestamp.

        Priority:
        1. Segment where start <= timestamp <= end (direct hit)
        2. Nearest segment by start time (closest match)
        """
        # Direct hit — timestamp falls within a segment
        for seg in segments:
            if seg["timestamp_start"] <= timestamp <= seg["timestamp_end"]:
                return seg

        # Closest match — find segment with nearest start time
        best = segments[0]
        best_distance = abs(segments[0]["timestamp_start"] - timestamp)

        for seg in segments[1:]:
            distance = min(
                abs(seg["timestamp_start"] - timestamp),
                abs(seg["timestamp_end"] - timestamp),
            )
            if distance < best_distance:
                best = seg
                best_distance = distance

        return best


# ─────────────────────────────────────────────────────────────────
# Standalone convenience function
# ─────────────────────────────────────────────────────────────────

def get_conversation_moment(
    meeting_id: int,
    timestamp: float,
    context_window: float = 5.0,
    extract_audio: bool = True,
) -> dict:
    """
    Get the conversation moment at a timestamp — standalone entry point.

    Bootstraps a database connection and returns the matching segment
    and audio snippet.

    Args:
        meeting_id: The meeting to look up.
        timestamp: The target time in seconds from meeting start.
        context_window: Seconds of surrounding context.
        extract_audio: Whether to extract an audio snippet.

    Returns:
        Dictionary with segment, context, audio_snippet, meeting_id, timestamp.

    Example::

        from memorylens.memory_engine.conversation_replay import get_conversation_moment

        moment = get_conversation_moment(meeting_id=1, timestamp=42.0)
        print(moment["segment"]["speaker"], "said:", moment["segment"]["text"])
    """
    db = DatabaseManager()
    db.init_db()
    replay = ConversationReplay(db_manager=db)
    return replay.get_moment(
        meeting_id=meeting_id,
        timestamp=timestamp,
        context_window=context_window,
        extract_audio=extract_audio,
    )
