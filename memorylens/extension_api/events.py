"""
MemoryLens Extension API Event Models.

Pydantic models for events received from the browser extension.
"""

from typing import Optional

from pydantic import BaseModel, Field


class SpeakerEvent(BaseModel):
    """Event sent when the active speaker changes in the meeting UI."""

    event: str = Field(default="speaker_change", description="Event type identifier.")
    speaker: str = Field(..., description="Name of the current active speaker.")
    timestamp: float = Field(..., description="Seconds since meeting start.")

    model_config = {"json_schema_extra": {
        "example": {
            "event": "speaker_change",
            "speaker": "Rahul",
            "timestamp": 1023,
        }
    }}


class MeetingDetectedEvent(BaseModel):
    """Event sent when the extension detects a meeting has started."""

    event: str = Field(default="meeting_detected", description="Event type identifier.")
    platform: str = Field(..., description="Meeting platform (googlemeet, zoom, teams).")
    meeting_url: Optional[str] = Field(None, description="URL of the meeting.")
    participants: Optional[list[str]] = Field(None, description="Known participant names.")

    model_config = {"json_schema_extra": {
        "example": {
            "event": "meeting_detected",
            "platform": "googlemeet",
            "meeting_url": "https://meet.google.com/abc-defg-hij",
            "participants": ["Rahul", "Priya", "Aman"],
        }
    }}


class MeetingEndedEvent(BaseModel):
    """Event sent when the extension detects a meeting has ended."""

    event: str = Field(default="meeting_ended", description="Event type identifier.")
    duration: Optional[float] = Field(None, description="Meeting duration in seconds.")

    model_config = {"json_schema_extra": {
        "example": {
            "event": "meeting_ended",
            "duration": 3600.0,
        }
    }}


class GenericExtensionEvent(BaseModel):
    """A generic event from the browser extension."""

    event: str = Field(..., description="Event type identifier.")
    speaker: Optional[str] = Field(None, description="Speaker name, if applicable.")
    timestamp: Optional[float] = Field(None, description="Timestamp in seconds.")
    platform: Optional[str] = Field(None, description="Meeting platform.")
    meeting_url: Optional[str] = Field(None, description="Meeting URL.")
    participants: Optional[list[str]] = Field(None, description="Participant names.")
    duration: Optional[float] = Field(None, description="Duration in seconds.")
    data: Optional[dict] = Field(None, description="Additional event data.")
