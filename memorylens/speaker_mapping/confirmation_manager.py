"""
MemoryLens Confirmation Manager.

Handles first-meeting speaker confirmation flow.
When MemoryLens encounters a new speaker for the first time,
this module manages the confirmation workflow.
"""

from typing import Optional

from memorylens.shared.logging import get_logger

logger = get_logger("speaker_mapping.confirmation_manager")


class PendingConfirmation:
    """Represents a pending speaker confirmation request."""

    def __init__(
        self,
        speaker_label: str,
        suggested_name: Optional[str] = None,
        meeting_id: Optional[int] = None,
    ) -> None:
        self.speaker_label = speaker_label
        self.suggested_name = suggested_name
        self.meeting_id = meeting_id
        self.confirmed: bool = False
        self.confirmed_name: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "speaker_label": self.speaker_label,
            "suggested_name": self.suggested_name,
            "meeting_id": self.meeting_id,
            "confirmed": self.confirmed,
            "confirmed_name": self.confirmed_name,
        }


class ConfirmationManager:
    """
    Manages speaker identity confirmation for first-time speakers.

    When the system encounters a speaker it hasn't seen before,
    it may suggest a name (from anchoring, participant list, etc.)
    and queue a confirmation for the user to verify.
    """

    def __init__(self) -> None:
        """Initialize the confirmation manager."""
        self._pending: dict[str, PendingConfirmation] = {}
        self._confirmed_speakers: set[str] = set()
        logger.info("ConfirmationManager initialized.")

    def needs_confirmation(self, speaker_label: str) -> bool:
        """
        Check if a speaker needs identity confirmation.

        Args:
            speaker_label: The speaker's diarization label.

        Returns:
            True if the speaker hasn't been confirmed yet.
        """
        return speaker_label not in self._confirmed_speakers

    def request_confirmation(
        self,
        speaker_label: str,
        suggested_name: Optional[str] = None,
        meeting_id: Optional[int] = None,
    ) -> PendingConfirmation:
        """
        Create a confirmation request for a speaker.

        Args:
            speaker_label: The speaker's diarization label.
            suggested_name: A suggested real name (from anchoring, etc.).
            meeting_id: The meeting where this speaker was detected.

        Returns:
            The pending confirmation object.
        """
        confirmation = PendingConfirmation(
            speaker_label=speaker_label,
            suggested_name=suggested_name,
            meeting_id=meeting_id,
        )
        self._pending[speaker_label] = confirmation
        logger.info(
            "Confirmation requested: %s (suggested: %s)",
            speaker_label, suggested_name,
        )
        return confirmation

    def confirm_speaker(self, speaker_label: str, real_name: str) -> None:
        """
        Confirm a speaker's identity.

        Args:
            speaker_label: The diarization label.
            real_name: The confirmed real name.
        """
        if speaker_label in self._pending:
            self._pending[speaker_label].confirmed = True
            self._pending[speaker_label].confirmed_name = real_name

        self._confirmed_speakers.add(speaker_label)
        logger.info("Speaker confirmed: %s → %s", speaker_label, real_name)

    def get_pending(self) -> list[PendingConfirmation]:
        """Get all pending (unconfirmed) speaker confirmations."""
        return [c for c in self._pending.values() if not c.confirmed]

    def get_confirmed_mapping(self) -> dict[str, str]:
        """Get mapping of confirmed speaker labels to real names."""
        return {
            c.speaker_label: c.confirmed_name
            for c in self._pending.values()
            if c.confirmed and c.confirmed_name
        }

    def clear(self) -> None:
        """Clear all pending confirmations."""
        self._pending.clear()
