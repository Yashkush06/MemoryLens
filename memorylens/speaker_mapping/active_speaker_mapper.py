"""
MemoryLens Active Speaker Mapper.

Maps browser extension "active speaker" events onto transcript timestamps
to identify who is speaking at any given moment.
"""

from typing import Optional

from memorylens.shared.logging import get_logger

logger = get_logger("speaker_mapping.active_speaker_mapper")


class SpeakerEvent:
    """Represents a speaker change event from the browser extension."""

    def __init__(self, speaker: str, timestamp: float) -> None:
        self.speaker = speaker
        self.timestamp = timestamp

    def to_dict(self) -> dict:
        return {"speaker": self.speaker, "timestamp": self.timestamp}

    def __repr__(self) -> str:
        return f"<SpeakerEvent(speaker='{self.speaker}', ts={self.timestamp})>"


class ActiveSpeakerMapper:
    """
    Maps active speaker events from the browser extension to transcript segments.

    The browser extension detects the currently highlighted/active speaker
    in the meeting UI (Google Meet, Zoom, Teams) and sends timestamped events.
    This mapper uses those events to attribute transcript segments to speakers.
    """

    def __init__(self) -> None:
        """Initialize the active speaker mapper."""
        self._events: list[SpeakerEvent] = []
        logger.info("ActiveSpeakerMapper initialized.")

    def add_event(self, speaker: str, timestamp: float) -> None:
        """
        Record a speaker change event.

        Args:
            speaker: Name of the active speaker.
            timestamp: Timestamp (in seconds from meeting start) of the event.
        """
        event = SpeakerEvent(speaker=speaker, timestamp=timestamp)
        self._events.append(event)
        self._events.sort(key=lambda e: e.timestamp)
        logger.debug("Speaker event: %s at %.2f", speaker, timestamp)

    def get_speaker_at(self, timestamp: float) -> str:
        """
        Determine who is speaking at a given timestamp.

        Args:
            timestamp: Time in seconds from the start of the meeting.

        Returns:
            Speaker name, or 'unknown' if no events before this timestamp.
        """
        if not self._events:
            return "unknown"

        current_speaker = "unknown"
        for event in self._events:
            if event.timestamp <= timestamp:
                current_speaker = event.speaker
            else:
                break

        return current_speaker

    def get_events(self) -> list[dict]:
        """Return all recorded events as dictionaries."""
        return [e.to_dict() for e in self._events]

    def clear(self) -> None:
        """Clear all recorded events (e.g., at end of meeting)."""
        self._events.clear()
        logger.info("Speaker events cleared.")

    @property
    def event_count(self) -> int:
        """Return the number of recorded events."""
        return len(self._events)
