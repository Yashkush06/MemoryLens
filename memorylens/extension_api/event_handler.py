"""
MemoryLens Extension Event Handler.

Processes incoming events from the browser extension and delegates
meeting lifecycle management to the ``MeetingStateManager``.

Event routing::

    meeting_start / meeting_detected  →  state_manager.start_meeting()
    speaker_change                    →  state_manager.update_active_speaker()
    meeting_end / meeting_ended       →  state_manager.end_meeting()
"""

from __future__ import annotations

from typing import Optional

from memorylens.audio.audio_manager import AudioManager
from memorylens.database.db_manager import DatabaseManager
from memorylens.extension_api.events import GenericExtensionEvent
from memorylens.memory_engine.meeting_processor import MeetingProcessor
from memorylens.memory_engine.meeting_state_manager import MeetingStateManager, MeetingStatus
from memorylens.shared.logging import get_logger

logger = get_logger("extension_api.event_handler")


class EventHandler:
    """
    Thin dispatcher that routes browser extension events to the
    ``MeetingStateManager``.

    The handler itself is stateless — all meeting state lives in the
    manager. This makes it easy to test and to share the manager
    across the API and CLI entry points.
    """

    def __init__(
        self,
        audio_manager: Optional[AudioManager] = None,
        db_manager: Optional[DatabaseManager] = None,
        meeting_processor: Optional[MeetingProcessor] = None,
        state_manager: Optional[MeetingStateManager] = None,
    ) -> None:
        audio_mgr = audio_manager or AudioManager()

        self.state_manager = state_manager or MeetingStateManager(
            audio_manager=audio_mgr,
            db_manager=db_manager,
            meeting_processor=meeting_processor,
        )

        # Keep a reference so routes.py can inject deps
        self._meeting_processor = meeting_processor

        # Event log (raw events for debugging)
        self._event_log: list[dict] = []

        logger.info("EventHandler initialized.")

    # ─── Dependency injection ─────────────────────────────────────

    def set_db_manager(self, db_manager: DatabaseManager) -> None:
        """Inject DB manager into the state manager."""
        self.state_manager.set_db_manager(db_manager)

    def set_meeting_processor(self, processor: MeetingProcessor) -> None:
        """Inject meeting processor into the state manager."""
        self._meeting_processor = processor
        self.state_manager.set_meeting_processor(processor)

    # ─── Main dispatch ────────────────────────────────────────────

    def handle_event(self, event: GenericExtensionEvent) -> dict:
        """
        Process an incoming extension event.

        Routes to the ``MeetingStateManager`` based on event type.

        Args:
            event: The generic event from the browser extension.

        Returns:
            Response dict with status and relevant data.
        """
        event_type = event.event
        self._event_log.append(event.model_dump())
        logger.info("Event received: type=%s", event_type)

        handlers = {
            "meeting_start": self._handle_meeting_start,
            "meeting_detected": self._handle_meeting_start,
            "speaker_change": self._handle_speaker_change,
            "meeting_end": self._handle_meeting_end,
            "meeting_ended": self._handle_meeting_end,
        }

        handler_fn = handlers.get(event_type)
        if handler_fn is None:
            logger.warning("Unknown event type: %s", event_type)
            return {"status": "unknown_event", "event_type": event_type}

        return handler_fn(event)

    # ─── Event handlers ───────────────────────────────────────────

    def _handle_meeting_start(self, event: GenericExtensionEvent) -> dict:
        """Delegate meeting_start to the state manager."""
        try:
            return self.state_manager.start_meeting(
                title=event.data.get("title") if event.data else None,
                participants=event.participants,
                platform=event.platform,
            )
        except RuntimeError as e:
            return {"status": "error", "message": str(e)}

    def _handle_speaker_change(self, event: GenericExtensionEvent) -> dict:
        """Delegate speaker_change to the state manager."""
        if event.speaker is None or event.timestamp is None:
            return {"status": "error", "message": "Missing speaker or timestamp."}

        return self.state_manager.update_active_speaker(
            name=event.speaker,
            timestamp=event.timestamp,
        )

    def _handle_meeting_end(self, event: GenericExtensionEvent) -> dict:
        """Delegate meeting_end to the state manager."""
        try:
            return self.state_manager.end_meeting()
        except RuntimeError as e:
            return {"status": "error", "message": str(e)}

    # ─── Accessors ────────────────────────────────────────────────

    @property
    def is_meeting_active(self) -> bool:
        """True if a meeting is currently being recorded."""
        return self.state_manager.is_recording

    @property
    def current_meeting_id(self) -> Optional[int]:
        return self.state_manager.meeting_id

    def get_speaker_events(self) -> list[dict]:
        """Get the active speaker timeline."""
        return self.state_manager.get_speaker_timeline()

    def get_event_log(self) -> list[dict]:
        """Get the raw event log."""
        return list(self._event_log)

    def get_status(self) -> dict:
        """Get full status snapshot."""
        return self.state_manager.get_snapshot().to_dict()

    def clear(self) -> None:
        """Clear all state and event log."""
        self.state_manager._reset()
        self._event_log.clear()
        logger.info("EventHandler fully cleared.")
