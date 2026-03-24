"""
MemoryLens Meeting State Manager.

Tracks the full lifecycle of a meeting — from start to processing completion.

Responsibilities:
    - Meeting status (IDLE → RECORDING → PROCESSING → IDLE)
    - Meeting start/end time and duration
    - Audio recording state (start / stop via AudioManager)
    - Participant roster (auto-updated on speaker events)
    - Active speaker timeline (time-ordered speaker changes)
    - Database persistence (create meeting record on start, update on end)
    - Pipeline trigger (launch processing in a background thread on end)

Usage::

    from memorylens.memory_engine.meeting_state_manager import MeetingStateManager

    mgr = MeetingStateManager(audio_manager=am, db_manager=db, processor=proc)
    mgr.start_meeting(title="Sprint Review", participants=["Rahul", "Priya"])
    mgr.update_active_speaker("Rahul", timestamp=5.0)
    mgr.update_active_speaker("Priya", timestamp=12.3)
    result = mgr.end_meeting()
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from memorylens.audio.audio_manager import AudioManager
from memorylens.database.db_manager import DatabaseManager
from memorylens.memory_engine.meeting_processor import MeetingProcessor
from memorylens.shared.logging import get_logger
from memorylens.speaker_mapping.engine import SpeakerMappingEngine

logger = get_logger("memory_engine.meeting_state_manager")


# ─────────────────────────────────────────────────────────────────
# State enum
# ─────────────────────────────────────────────────────────────────

class MeetingStatus(str, Enum):
    """Meeting lifecycle states."""
    IDLE = "idle"
    RECORDING = "recording"
    PROCESSING = "processing"


# ─────────────────────────────────────────────────────────────────
# Speaker timeline entry
# ─────────────────────────────────────────────────────────────────

@dataclass
class SpeakerTimelineEntry:
    """A single entry in the active speaker timeline."""
    speaker: str
    timestamp: float

    def to_dict(self) -> dict:
        return {"speaker": self.speaker, "timestamp": self.timestamp}


# ─────────────────────────────────────────────────────────────────
# Meeting snapshot
# ─────────────────────────────────────────────────────────────────

@dataclass
class MeetingSnapshot:
    """Immutable snapshot of meeting state at a point in time."""
    status: str
    meeting_id: Optional[int]
    title: Optional[str]
    start_time: Optional[float]
    duration: Optional[float]
    participants: list[str]
    speaker_timeline: list[dict]
    is_recording: bool
    audio_path: Optional[str]

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "meeting_id": self.meeting_id,
            "title": self.title,
            "start_time": self.start_time,
            "duration": self.duration,
            "participants": self.participants,
            "speaker_count": len(self.speaker_timeline),
            "is_recording": self.is_recording,
            "audio_path": self.audio_path,
        }


# ─────────────────────────────────────────────────────────────────
# MeetingStateManager
# ─────────────────────────────────────────────────────────────────

class MeetingStateManager:
    """
    Tracks the full lifecycle and state of a meeting.

    State machine::

        IDLE ──(start_meeting)──▸ RECORDING
                                      │
                            (update_active_speaker)
                                      │
        IDLE ◂──(done)── PROCESSING ◂──(end_meeting)──┘

    Thread-safe: all state transitions acquire a lock.
    """

    def __init__(
        self,
        audio_manager: Optional[AudioManager] = None,
        db_manager: Optional[DatabaseManager] = None,
        meeting_processor: Optional[MeetingProcessor] = None,
        speaker_engine: Optional[SpeakerMappingEngine] = None,
    ) -> None:
        """
        Initialize the meeting state manager.

        Args:
            audio_manager: Controls audio recording.
            db_manager: Creates/updates meeting records.
            meeting_processor: Runs the processing pipeline on end.
            speaker_engine: Tracks speaker events.
        """
        self._audio_manager = audio_manager or AudioManager()
        self._db_manager = db_manager
        self._meeting_processor = meeting_processor
        self._speaker_engine = speaker_engine or SpeakerMappingEngine()

        # State
        self._status: MeetingStatus = MeetingStatus.IDLE
        self._meeting_id: Optional[int] = None
        self._title: Optional[str] = None
        self._start_time: Optional[float] = None
        self._audio_path: Optional[str] = None
        self._participants: list[str] = []
        self._speaker_timeline: list[SpeakerTimelineEntry] = []
        self._lock = threading.Lock()

        logger.info("MeetingStateManager initialized (status=%s).", self._status.value)

    # ─── Properties ───────────────────────────────────────────────

    @property
    def status(self) -> MeetingStatus:
        """Current meeting status."""
        return self._status

    @property
    def is_recording(self) -> bool:
        """True if currently recording a meeting."""
        return self._status == MeetingStatus.RECORDING

    @property
    def is_processing(self) -> bool:
        """True if a meeting is currently being processed."""
        return self._status == MeetingStatus.PROCESSING

    @property
    def meeting_id(self) -> Optional[int]:
        """ID of the current/last meeting."""
        return self._meeting_id

    @property
    def participants(self) -> list[str]:
        """Current participant list."""
        return list(self._participants)

    @property
    def duration(self) -> Optional[float]:
        """Elapsed duration in seconds since meeting start, or None."""
        if self._start_time is None:
            return None
        return time.time() - self._start_time

    # ─── Dependency injection ─────────────────────────────────────

    def set_db_manager(self, db_manager: DatabaseManager) -> None:
        """Inject the database manager."""
        self._db_manager = db_manager

    def set_meeting_processor(self, processor: MeetingProcessor) -> None:
        """Inject the meeting processor."""
        self._meeting_processor = processor

    # ─── start_meeting ────────────────────────────────────────────

    def start_meeting(
        self,
        title: Optional[str] = None,
        participants: Optional[list[str]] = None,
        platform: Optional[str] = None,
    ) -> dict:
        """
        Start a new meeting.

        Actions:
            1. Validate state (must be IDLE)
            2. Create meeting record in the database
            3. Start audio recording
            4. Reset speaker engine
            5. Transition to RECORDING

        Args:
            title: Optional meeting title.
            participants: Optional initial participant list.
            platform: Meeting platform (googlemeet, zoom, teams).

        Returns:
            Dict with meeting_id, status, audio_path.

        Raises:
            RuntimeError: If a meeting is already in progress.
        """
        with self._lock:
            if self._status != MeetingStatus.IDLE:
                msg = f"Cannot start meeting: currently in state '{self._status.value}'."
                logger.warning(msg)
                raise RuntimeError(msg)

            logger.info(
                "▶ Meeting starting — title='%s', participants=%s, platform=%s",
                title, participants, platform,
            )

            # Store metadata
            self._title = title
            self._participants = list(participants or [])
            self._start_time = time.time()

            # Create DB record
            meeting_id = None
            if self._db_manager is not None:
                meeting = self._db_manager.store_meeting(
                    title=title,
                    status="recording",
                )
                meeting_id = meeting.id
                self._meeting_id = meeting_id
                logger.info("  Database: meeting record created (id=%d).", meeting_id)

            # Start audio recording
            try:
                audio_path = self._audio_manager.start_meeting_recording()
                self._audio_path = str(audio_path)
                logger.info("  Audio: recording started → %s", self._audio_path)
            except Exception as e:
                logger.error("  Audio: failed to start recording — %s", e)
                raise RuntimeError(f"Failed to start recording: {e}") from e

            # Reset speaker state
            self._speaker_engine.reset()
            self._speaker_timeline.clear()

            # Transition
            self._status = MeetingStatus.RECORDING
            logger.info("  State: IDLE → RECORDING")

            return {
                "status": "ok",
                "meeting_id": meeting_id,
                "state": self._status.value,
                "audio_path": self._audio_path,
            }

    # ─── update_active_speaker ────────────────────────────────────

    def update_active_speaker(self, name: str, timestamp: float) -> dict:
        """
        Record a speaker change event.

        Can be called in any state — events are logged even if not recording
        (e.g. for late-start scenarios).

        Args:
            name: The speaker's display name.
            timestamp: Seconds since meeting start.

        Returns:
            Dict with speaker, timestamp, and participant count.
        """
        # Record in speaker engine (for the processing pipeline)
        self._speaker_engine.add_speaker_event(name, timestamp=timestamp)

        # Append to timeline
        self._speaker_timeline.append(
            SpeakerTimelineEntry(speaker=name, timestamp=timestamp)
        )

        # Track participant
        if name not in self._participants:
            self._participants.append(name)
            logger.info(
                "  New participant detected: '%s' (total: %d).",
                name, len(self._participants),
            )

        logger.info(
            "  Speaker → %s at %.2fs (state=%s, timeline=%d events).",
            name, timestamp, self._status.value, len(self._speaker_timeline),
        )

        return {
            "status": "ok",
            "speaker": name,
            "timestamp": timestamp,
            "participants": len(self._participants),
            "timeline_length": len(self._speaker_timeline),
        }

    # ─── end_meeting ──────────────────────────────────────────────

    def end_meeting(self) -> dict:
        """
        End the current meeting.

        Actions:
            1. Stop audio recording
            2. Calculate duration
            3. Update meeting record in DB
            4. Trigger processing pipeline (background thread)
            5. Transition to PROCESSING → IDLE

        Returns:
            Dict with meeting_id, duration, audio_path, processing status.

        Raises:
            RuntimeError: If no meeting is in progress.
        """
        with self._lock:
            if self._status != MeetingStatus.RECORDING:
                msg = f"Cannot end meeting: state is '{self._status.value}', expected 'recording'."
                logger.warning(msg)
                raise RuntimeError(msg)

            meeting_id = self._meeting_id
            logger.info("■ Meeting ending (id=%s)...", meeting_id)

            # ── 1. Stop audio recording ──────────────────────────
            audio_path = None
            try:
                path = self._audio_manager.stop_meeting_recording()
                if path:
                    audio_path = str(path)
                    self._audio_path = audio_path
                    logger.info("  Audio: recording stopped → %s", audio_path)
                else:
                    logger.warning("  Audio: no file returned after stop.")
            except Exception as e:
                logger.error("  Audio: failed to stop recording — %s", e)

            # ── 2. Calculate duration ────────────────────────────
            duration = None
            if self._start_time:
                duration = time.time() - self._start_time
                logger.info("  Duration: %.1f seconds.", duration)

            # ── 3. Collect speaker events ────────────────────────
            speaker_events = [e.to_dict() for e in self._speaker_timeline]
            logger.info("  Speaker events collected: %d.", len(speaker_events))

            # ── 4. Update DB record ──────────────────────────────
            if self._db_manager and meeting_id:
                import json
                self._db_manager.store_meeting(
                    meeting_id=meeting_id,
                    audio_path=audio_path,
                    participants=json.dumps(self._participants),
                    status="processing",
                )
                logger.info("  Database: meeting %d updated (status=processing).", meeting_id)

            # ── 5. Transition to PROCESSING ──────────────────────
            self._status = MeetingStatus.PROCESSING
            logger.info("  State: RECORDING → PROCESSING")

            # ── 6. Launch pipeline in background ─────────────────
            processing = False
            if audio_path and self._meeting_processor:
                thread = threading.Thread(
                    target=self._run_pipeline,
                    args=(audio_path, meeting_id, speaker_events),
                    daemon=True,
                    name=f"pipeline-meeting-{meeting_id}",
                )
                thread.start()
                processing = True
                logger.info("  Pipeline: triggered in background thread.")
            else:
                reasons = []
                if not audio_path:
                    reasons.append("no audio file")
                if not self._meeting_processor:
                    reasons.append("no processor configured")
                logger.warning("  Pipeline: skipped (%s).", ", ".join(reasons))
                self._reset()

            return {
                "status": "ok",
                "meeting_id": meeting_id,
                "duration": duration,
                "audio_path": audio_path,
                "participants": list(self._participants),
                "speaker_events_count": len(speaker_events),
                "processing": processing,
                "state": self._status.value,
            }

    # ─── Pipeline runner ──────────────────────────────────────────

    def _run_pipeline(
        self,
        audio_path: str,
        meeting_id: Optional[int],
        speaker_events: list[dict],
    ) -> None:
        """
        Run the meeting processing pipeline in a background thread.

        Resets state to IDLE on completion (success or failure).
        """
        try:
            logger.info(
                "  Pipeline started: audio=%s, meeting_id=%s, events=%d.",
                audio_path, meeting_id, len(speaker_events),
            )
            self._meeting_processor.process_meeting(
                audio_path=audio_path,
                meeting_id=meeting_id,
                speaker_events=speaker_events,
                title=self._title,
            )
            logger.info("  Pipeline completed for meeting %s.", meeting_id)
        except Exception as e:
            logger.error("  Pipeline FAILED for meeting %s: %s", meeting_id, e)
        finally:
            self._reset()

    # ─── State management ─────────────────────────────────────────

    def _reset(self) -> None:
        """Reset all meeting state back to IDLE."""
        self._status = MeetingStatus.IDLE
        self._meeting_id = None
        self._title = None
        self._start_time = None
        self._audio_path = None
        self._participants.clear()
        self._speaker_timeline.clear()
        self._speaker_engine.reset()
        logger.info("  State: → IDLE (reset).")

    # ─── Snapshot ─────────────────────────────────────────────────

    def get_snapshot(self) -> MeetingSnapshot:
        """
        Return an immutable snapshot of the current meeting state.

        Safe to call from any thread.
        """
        return MeetingSnapshot(
            status=self._status.value,
            meeting_id=self._meeting_id,
            title=self._title,
            start_time=self._start_time,
            duration=self.duration,
            participants=list(self._participants),
            speaker_timeline=[e.to_dict() for e in self._speaker_timeline],
            is_recording=self._audio_manager.is_recording,
            audio_path=self._audio_path,
        )

    def get_speaker_timeline(self) -> list[dict]:
        """Return the full active speaker timeline as dicts."""
        return [e.to_dict() for e in self._speaker_timeline]
