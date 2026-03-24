"""
MemoryLens Anchoring Engine.

Detects self-identifying phrases in transcripts to anchor speaker identities.
For example: "Hi, I'm Rahul" or "This is Priya speaking."
"""

import re
from typing import Optional

from memorylens.shared.logging import get_logger

logger = get_logger("speaker_mapping.anchoring_engine")

# Patterns that indicate self-identification
_ANCHOR_PATTERNS: list[re.Pattern] = [
    re.compile(r"(?:hi|hello|hey)[,.]?\s+(?:i'm|i am|this is)\s+(\w+)", re.IGNORECASE),
    re.compile(r"(?:my name is)\s+(\w+)", re.IGNORECASE),
    re.compile(r"(?:this is)\s+(\w+)\s+(?:speaking|here)", re.IGNORECASE),
    re.compile(r"(?:it's|its)\s+(\w+)\s+(?:here|speaking)", re.IGNORECASE),
]


class AnchoringEngine:
    """
    Detects self-referencing phrases in transcript text to anchor speaker identity.

    When a speaker says something like "Hi, I'm Rahul", this engine detects it
    and creates an anchor mapping from the diarization label to the real name.
    """

    def __init__(self) -> None:
        """Initialize the anchoring engine."""
        self._anchors: dict[str, str] = {}  # diarization_label → real_name
        logger.info("AnchoringEngine initialized.")

    def detect_anchors(
        self,
        text: str,
        speaker_label: str,
    ) -> Optional[str]:
        """
        Check if the text contains a self-identification phrase.

        Args:
            text: Transcript text to analyze.
            speaker_label: The current speaker label (from diarization).

        Returns:
            The detected name, or None if no anchor found.
        """
        for pattern in _ANCHOR_PATTERNS:
            match = pattern.search(text)
            if match:
                name = match.group(1).capitalize()
                self._anchors[speaker_label] = name
                logger.info(
                    "Anchor detected: '%s' → '%s' (from: '%s')",
                    speaker_label, name, text[:80],
                )
                return name

        return None

    def get_label_mapping(self) -> dict[str, str]:
        """
        Get the mapping of diarization labels to real names.

        Returns:
            Dictionary mapping speaker labels to detected real names.
        """
        return dict(self._anchors)

    def get_name_for_label(self, label: str) -> Optional[str]:
        """
        Get the real name for a diarization label, if anchored.

        Args:
            label: Diarization speaker label.

        Returns:
            Real name if found, None otherwise.
        """
        return self._anchors.get(label)

    def clear(self) -> None:
        """Clear all anchors."""
        self._anchors.clear()
