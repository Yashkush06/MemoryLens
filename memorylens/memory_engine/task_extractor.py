"""
MemoryLens Task Extractor.

Extracts structured tasks from transcript text using a pattern-based engine.

Architecture
------------
- ``BaseTaskExtractor`` — abstract protocol that any extractor must implement.
- ``RuleBasedTaskExtractor`` — ships by default; 12+ regex patterns with
  per-pattern confidence scores.
- ``LLMTaskExtractor`` — placeholder that forwards to a local LLM (Ollama).
- ``TaskExtractor`` — composite facade: runs the rule engine first and can
  optionally forward low-confidence results to the LLM.

Swap or extend extractors by implementing ``BaseTaskExtractor``.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Optional

from memorylens.shared.logging import get_logger

logger = get_logger("memory_engine.task_extractor")


# ─────────────────────────────────────────────────────────────────
# Data class
# ─────────────────────────────────────────────────────────────────

class ExtractedTask:
    """Represents a task extracted from a transcript."""

    def __init__(
        self,
        task: str,
        assigned_by: str = "unknown",
        assigned_to: str = "unknown",
        deadline: Optional[str] = None,
        confidence: float = 0.0,
        source: str = "rule",
    ) -> None:
        self.task = task
        self.assigned_by = assigned_by
        self.assigned_to = assigned_to
        self.deadline = deadline
        self.confidence = round(confidence, 2)
        self.source = source  # "rule" | "llm"

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "task": self.task,
            "assigned_by": self.assigned_by,
            "assigned_to": self.assigned_to,
            "deadline": self.deadline,
            "confidence": self.confidence,
        }

    def __repr__(self) -> str:
        return (
            f"<ExtractedTask(task='{self.task}', "
            f"by={self.assigned_by}, to={self.assigned_to}, "
            f"deadline={self.deadline}, confidence={self.confidence})>"
        )


# ─────────────────────────────────────────────────────────────────
# Abstract base
# ─────────────────────────────────────────────────────────────────

class BaseTaskExtractor(ABC):
    """
    Abstract interface for task extractors.

    Implement this to create a new extraction strategy (e.g. LLM-based).
    The only method that must be overridden is ``extract_from_text``.
    ``extract_from_transcript`` provides a default loop over segments.
    """

    @abstractmethod
    def extract_from_text(
        self,
        text: str,
        speaker: str = "unknown",
    ) -> list[ExtractedTask]:
        """
        Extract tasks from a single piece of transcript text.

        Args:
            text: The transcript text to analyse.
            speaker: The speaker who said this text.

        Returns:
            List of extracted tasks (may be empty).
        """
        ...

    def extract_from_transcript(
        self,
        segments: list[dict],
    ) -> list[ExtractedTask]:
        """
        Extract tasks from all segments in a transcript.

        Args:
            segments: List of dicts with ``text`` and ``speaker`` keys.

        Returns:
            All extracted tasks across every segment.
        """
        all_tasks: list[ExtractedTask] = []

        for segment in segments:
            text = segment.get("text", "")
            speaker = segment.get("speaker", "unknown")
            extracted = self.extract_from_text(text, speaker)
            all_tasks.extend(extracted)

        logger.info("Extracted %d tasks from %d segments.", len(all_tasks), len(segments))
        return all_tasks


# ─────────────────────────────────────────────────────────────────
# Deadline extraction (shared utility)
# ─────────────────────────────────────────────────────────────────

# Common deadline phrases
_DEADLINE_PATTERN = re.compile(
    r"\b(?:by|before|due|until|no later than|deadline is)\s+"
    r"((?:end of day|eod|eow|end of week|tomorrow|today|tonight|"
    r"next\s+\w+|this\s+\w+|"
    r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
    r"(?:\s+\w+)?|"  # "Friday evening", "Monday morning"
    r"\d{1,2}(?:st|nd|rd|th)?(?:\s+\w+)?|"  # "5th March", "15th"
    r"\w+\s+\d{1,2}(?:st|nd|rd|th)?"  # "March 5th"
    r"))\b",
    re.IGNORECASE,
)


def _extract_deadline(text: str) -> Optional[str]:
    """
    Extract a deadline phrase from text.

    Args:
        text: Input text to scan.

    Returns:
        Deadline string or None.
    """
    match = _DEADLINE_PATTERN.search(text)
    if match:
        return match.group(1).strip().rstrip(".,;:!?")
    return None


def _strip_deadline(text: str, deadline: Optional[str]) -> str:
    """Remove the deadline phrase from the task description."""
    if not deadline:
        return text
    # Remove "by <deadline>" and similar from the task text
    cleaned = re.sub(
        r"\s*(?:by|before|due|until|no later than|deadline is)\s+" + re.escape(deadline),
        "",
        text,
        flags=re.IGNORECASE,
    )
    return cleaned.strip().rstrip(".,;:!?")


# ─────────────────────────────────────────────────────────────────
# Pattern definitions
# ─────────────────────────────────────────────────────────────────

class _TaskPattern:
    """A single pattern rule with metadata."""

    def __init__(
        self,
        name: str,
        pattern: re.Pattern,
        confidence: float,
        assignee_group: Optional[int],
        task_group: int,
        self_assigned: bool = False,
    ) -> None:
        """
        Args:
            name: Human-readable pattern name for logging.
            pattern: Compiled regex.
            confidence: Base confidence score (0.0–1.0).
            assignee_group: Regex group index for the assignee name (None if self-assigned).
            task_group: Regex group index for the task description.
            self_assigned: If True, the speaker is both assigner and assignee.
        """
        self.name = name
        self.pattern = pattern
        self.confidence = confidence
        self.assignee_group = assignee_group
        self.task_group = task_group
        self.self_assigned = self_assigned


# All patterns ordered by confidence (highest first)
_PATTERNS: list[_TaskPattern] = [
    # ── Direct delegation (high confidence) ───────────────────────

    # "Aman please finish the security audit"
    _TaskPattern(
        name="please_do",
        pattern=re.compile(
            r"(\w+)[,]?\s+(?:please|pls)\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.90,
        assignee_group=1,
        task_group=2,
    ),

    # "Aman, can you complete the report"
    _TaskPattern(
        name="can_you",
        pattern=re.compile(
            r"(\w+)[,]?\s+can\s+you\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.85,
        assignee_group=1,
        task_group=2,
    ),

    # "Could you handle the deployment, Priya"
    _TaskPattern(
        name="could_you",
        pattern=re.compile(
            r"(?:could|would)\s+you\s+(\w[\w\s]+?)(?:[,]?\s+(\w+))?$",
            re.IGNORECASE,
        ),
        confidence=0.80,
        assignee_group=2,  # name at the end (optional)
        task_group=1,
    ),

    # "Assigned to Priya: update the dashboard"
    _TaskPattern(
        name="assigned_to",
        pattern=re.compile(
            r"assigned\s+to\s+(\w+)[:\s]+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.95,
        assignee_group=1,
        task_group=2,
    ),

    # "Aman, you handle the testing"
    _TaskPattern(
        name="you_handle",
        pattern=re.compile(
            r"(\w+)[,]?\s+you\s+(?:handle|take|do|manage|own|lead|cover)\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.85,
        assignee_group=1,
        task_group=2,
    ),

    # ── Instruction patterns (medium-high confidence) ─────────────

    # "Make sure to complete the testing"  /  "Aman, make sure to ..."
    _TaskPattern(
        name="make_sure",
        pattern=re.compile(
            r"(?:(\w+)[,]?\s+)?make\s+sure\s+(?:to\s+)?(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.80,
        assignee_group=1,  # optional name at start
        task_group=2,
    ),

    # "You need to finish the deployment"  /  "Aman, you need to ..."
    _TaskPattern(
        name="need_to",
        pattern=re.compile(
            r"(?:(\w+)[,]?\s+)?(?:you\s+)?need\s+to\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.80,
        assignee_group=1,
        task_group=2,
    ),

    # "Don't forget to send the invoice"
    _TaskPattern(
        name="dont_forget",
        pattern=re.compile(
            r"(?:don'?t|do\s+not)\s+forget\s+to\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.75,
        assignee_group=None,  # usually addressed to someone in context
        task_group=1,
    ),

    # "Remember to update the docs"
    _TaskPattern(
        name="remember_to",
        pattern=re.compile(
            r"remember\s+to\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.70,
        assignee_group=None,
        task_group=1,
    ),

    # ── Self-assignment (medium confidence) ───────────────────────

    # "I'll handle the UI redesign"
    _TaskPattern(
        name="ill_do",
        pattern=re.compile(
            r"I'?ll\s+(?:handle|do|finish|complete|work\s+on|take\s+care\s+of|"
            r"take\s+on|manage|cover|own|send|write|prepare|update|fix|review)\s+"
            r"(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.80,
        assignee_group=None,
        task_group=1,
        self_assigned=True,
    ),

    # "I can take care of the testing"
    _TaskPattern(
        name="i_can",
        pattern=re.compile(
            r"I\s+(?:can|will|am\s+going\s+to|shall|'m\s+going\s+to)\s+"
            r"(?:handle|do|finish|complete|work\s+on|take\s+care\s+of|"
            r"take\s+on|manage|cover|own|send|write|prepare|update|fix|review)\s+"
            r"(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.75,
        assignee_group=None,
        task_group=1,
        self_assigned=True,
    ),

    # "Let me handle the security review"
    _TaskPattern(
        name="let_me",
        pattern=re.compile(
            r"let\s+me\s+(?:handle|do|finish|complete|work\s+on|take\s+care\s+of|"
            r"take\s+on|manage|cover|own)\s+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.75,
        assignee_group=None,
        task_group=1,
        self_assigned=True,
    ),

    # ── Weak signals (lower confidence) ───────────────────────────

    # "Due by Friday: security audit"
    _TaskPattern(
        name="due_by",
        pattern=re.compile(
            r"due\s+(?:by|on|before)\s+\w[\w\s]*?[:\s]+(\w[\w\s]+)",
            re.IGNORECASE,
        ),
        confidence=0.70,
        assignee_group=None,
        task_group=1,
    ),

    # ── Task announcement patterns ────────────────────────────────

    # "My task for today is I have to build..." / "The task for today is..."
    # "My task is to finish the report" / "Our task is to update..."
    # "My task for today is better integration..."
    _TaskPattern(
        name="task_for_today",
        pattern=re.compile(
            r"(?:my|our|the|your|his|her|their)\s+task(?:\s+for\s+(?:today|this\s+\w+))?\s+is\s+"
            r"(?:to\s+|that\s+)?(?:(?:I|we|you|they|he|she)\s+(?:have\s+to|need\s+to|must|should|will|am\s+going\s+to)\s+)?"
            r"([\w\s,]+)",
            re.IGNORECASE,
        ),
        confidence=0.82,
        assignee_group=None,
        task_group=1,
        self_assigned=True,
    ),

    # "We have to integrate..." / "We need to deploy..." / "We must finish..."
    _TaskPattern(
        name="we_have_to",
        pattern=re.compile(
            r"\bwe\s+(?:have\s+to|need\s+to|must|are\s+going\s+to|should|ought\s+to)\s+"
            r"(\w[\w\s,]+)",
            re.IGNORECASE,
        ),
        confidence=0.75,
        assignee_group=None,
        task_group=1,
    ),

    # "I have to submit the report" / "I must finish this by Friday"
    _TaskPattern(
        name="i_have_to",
        pattern=re.compile(
            r"\bI\s+(?:have\s+to|must|am\s+supposed\s+to|am\s+going\s+to|should)\s+"
            r"(\w[\w\s,]+)",
            re.IGNORECASE,
        ),
        confidence=0.72,
        assignee_group=None,
        task_group=1,
        self_assigned=True,
    ),

    # "We should finish the design" / "We ought to update the docs"
    _TaskPattern(
        name="we_should",
        pattern=re.compile(
            r"\bwe\s+(?:should|ought\s+to)\s+(\w[\w\s,]+)",
            re.IGNORECASE,
        ),
        confidence=0.65,
        assignee_group=None,
        task_group=1,
    ),

    # "We need to ..." (standalone, slightly different phrasing from we_have_to)
    # e.g. "We need to make sure the integration works"
    _TaskPattern(
        name="need_to_we",
        pattern=re.compile(
            r"\b(?:we|you|they)\s+need\s+to\s+(\w[\w\s,]+)",
            re.IGNORECASE,
        ),
        confidence=0.70,
        assignee_group=None,
        task_group=1,
    ),
]


# ─────────────────────────────────────────────────────────────────
# Rule-based extractor
# ─────────────────────────────────────────────────────────────────

class RuleBasedTaskExtractor(BaseTaskExtractor):
    """
    Extracts tasks using 12+ regex patterns with confidence scoring.

    Each pattern has a base confidence. A deadline boost (+0.05) is applied
    when a deadline phrase is also detected, since the presence of a deadline
    strongly implies a real task.
    """

    DEADLINE_CONFIDENCE_BOOST: float = 0.05

    def __init__(self) -> None:
        """Initialize the rule-based extractor."""
        logger.info(
            "RuleBasedTaskExtractor initialized — %d patterns loaded.",
            len(_PATTERNS),
        )

    def extract_from_text(
        self,
        text: str,
        speaker: str = "unknown",
    ) -> list[ExtractedTask]:
        """
        Extract tasks from a single line of transcript text.

        All matching patterns are evaluated. If multiple patterns match,
        the one with the highest confidence wins.

        Args:
            text: Transcript text to analyse.
            speaker: The speaker who said this text.

        Returns:
            List containing 0 or 1 ExtractedTask.
        """
        text = text.strip()
        if not text:
            return []

        best: Optional[ExtractedTask] = None
        best_confidence: float = 0.0

        # Extract deadline once — shared across all pattern attempts
        deadline = _extract_deadline(text)

        for pat in _PATTERNS:
            match = pat.pattern.search(text)
            if not match:
                continue

            # ── Determine task description ────────────────────────
            raw_task = match.group(pat.task_group).strip()
            task_text = _strip_deadline(raw_task, deadline)

            # Skip trivially short tasks
            if len(task_text) < 3:
                continue

            # ── Determine assignee ────────────────────────────────
            if pat.self_assigned:
                assigned_to = speaker
            elif pat.assignee_group is not None:
                group_val = match.group(pat.assignee_group)
                assigned_to = group_val.strip().capitalize() if group_val else "unknown"
            else:
                assigned_to = "unknown"

            # ── Calculate confidence ──────────────────────────────
            confidence = pat.confidence
            if deadline:
                confidence = min(1.0, confidence + self.DEADLINE_CONFIDENCE_BOOST)

            # ── Keep best match ───────────────────────────────────
            if confidence > best_confidence:
                best_confidence = confidence
                best = ExtractedTask(
                    task=task_text,
                    assigned_by=speaker,
                    assigned_to=assigned_to,
                    deadline=deadline,
                    confidence=confidence,
                    source="rule",
                )

                logger.debug(
                    "Pattern '%s' matched (conf=%.2f): \"%s\" → %s",
                    pat.name, confidence, task_text[:60], assigned_to,
                )

        return [best] if best else []


# ─────────────────────────────────────────────────────────────────
# LLM-based extractor (placeholder)
# ─────────────────────────────────────────────────────────────────

class LLMTaskExtractor(BaseTaskExtractor):
    """
    Extracts tasks by forwarding transcript text to a local LLM via Ollama.

    **This is a placeholder.** To activate, set ``MEMORYLENS_USE_OLLAMA=true``
    and ensure Ollama is running locally.

    Replace the ``_call_llm`` method with a real Ollama / OpenAI call.
    """

    def __init__(self, model: str = "llama3", ollama_url: str = "http://localhost:11434") -> None:
        self._model = model
        self._ollama_url = ollama_url
        logger.info("LLMTaskExtractor initialized (model=%s) — placeholder mode.", model)

    def extract_from_text(
        self,
        text: str,
        speaker: str = "unknown",
    ) -> list[ExtractedTask]:
        """
        Extract tasks using an LLM.

        Currently returns an empty list. Replace ``_call_llm`` with a
        real implementation to activate.
        """
        # In a real implementation you would:
        #   1. Build a prompt with the transcript text
        #   2. Call self._call_llm(prompt)
        #   3. Parse the JSON response into ExtractedTask objects
        logger.debug("LLM extraction skipped (placeholder) for: %s", text[:80])
        return []

    def _call_llm(self, prompt: str) -> str:
        """
        Call the local LLM. Override this method with a real implementation.

        Example (using httpx)::

            import httpx, json
            resp = httpx.post(
                f"{self._ollama_url}/api/generate",
                json={"model": self._model, "prompt": prompt, "stream": False},
            )
            return resp.json()["response"]
        """
        raise NotImplementedError("LLM integration not yet implemented.")


# ─────────────────────────────────────────────────────────────────
# Composite facade (default export)
# ─────────────────────────────────────────────────────────────────

class TaskExtractor(BaseTaskExtractor):
    """
    Composite task extractor — the default used by the pipeline.

    Strategy:
        1. Run the rule-based extractor on every segment.
        2. (Optional) For segments where the rule engine found nothing,
           forward to the LLM extractor if enabled.

    This gives fast, deterministic results for common patterns while
    allowing an LLM to catch nuanced or unusual phrasings.
    """

    def __init__(
        self,
        use_llm: bool = False,
        llm_extractor: Optional[LLMTaskExtractor] = None,
    ) -> None:
        """
        Args:
            use_llm: Whether to use the LLM fallback.
            llm_extractor: Custom LLM extractor instance.
        """
        self._rule_engine = RuleBasedTaskExtractor()
        self._use_llm = use_llm
        self._llm_engine = llm_extractor or (LLMTaskExtractor() if use_llm else None)

        mode = "rule + LLM" if use_llm else "rule-only"
        logger.info("TaskExtractor initialized (%s).", mode)

    def extract_from_text(
        self,
        text: str,
        speaker: str = "unknown",
    ) -> list[ExtractedTask]:
        """
        Extract tasks using the rule engine, with optional LLM fallback.

        Args:
            text: Transcript text to analyse.
            speaker: The speaker who said this text.

        Returns:
            List of extracted tasks.
        """
        # Rule-based first
        tasks = self._rule_engine.extract_from_text(text, speaker)

        # LLM fallback for unmatched text
        if not tasks and self._use_llm and self._llm_engine:
            tasks = self._llm_engine.extract_from_text(text, speaker)

        return tasks
