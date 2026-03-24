"""
MemoryLens Summary Generator.

Analyses transcript segments and extracted tasks to produce a structured
meeting summary containing:

- A natural-language **summary paragraph**
- **Key discussion topics** (extracted via keyword frequency)
- **Detected tasks** with assignees and deadlines
- **Participants** list

Designed for future LLM upgrade — replace ``_generate_paragraph`` with an
LLM call for richer, more natural summaries.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Optional

from memorylens.memory_engine.task_extractor import ExtractedTask
from memorylens.shared.logging import get_logger
from memorylens.shared.utils import format_timestamp

logger = get_logger("memory_engine.summary_generator")

# ─────────────────────────────────────────────────────────────────
# Stop-words stripped when extracting topic keywords
# ─────────────────────────────────────────────────────────────────

_STOP_WORDS: set[str] = {
    "i", "me", "my", "we", "our", "you", "your", "he", "she", "it",
    "they", "them", "this", "that", "these", "those", "the", "a", "an",
    "is", "are", "was", "were", "be", "been", "being", "have", "has",
    "had", "do", "does", "did", "will", "would", "shall", "should",
    "can", "could", "may", "might", "must", "need", "dare", "ought",
    "to", "of", "in", "for", "on", "with", "at", "by", "from", "as",
    "into", "about", "between", "through", "during", "before", "after",
    "and", "but", "or", "nor", "not", "so", "yet", "both", "either",
    "neither", "if", "then", "than", "when", "while", "where", "how",
    "what", "which", "who", "whom", "why", "all", "each", "every",
    "some", "any", "no", "just", "also", "very", "really", "actually",
    "like", "think", "know", "want", "going", "get", "got", "let",
    "make", "sure", "please", "ok", "okay", "yeah", "yes", "right",
    "well", "thing", "things", "way", "much", "many", "more", "most",
    "other", "up", "out", "now", "here", "there", "its", "it's",
    "don't", "didn't", "doesn't", "won't", "can't", "couldn't",
    "shouldn't", "wouldn't", "isn't", "aren't", "wasn't", "weren't",
    "i'll", "i'm", "we'll", "we're", "you'll", "you're", "they'll",
    "he's", "she's", "that's", "there's", "what's", "who's",
    "one", "two", "still", "even", "been", "being", "over", "said",
    "only", "see", "look", "come", "take", "put", "give", "use",
    "work", "go", "say", "tell", "talk", "call",
}

_WORD_RE = re.compile(r"[a-zA-Z]{3,}")


# ─────────────────────────────────────────────────────────────────
# Structured summary result
# ─────────────────────────────────────────────────────────────────

class MeetingSummary:
    """Structured meeting summary data."""

    def __init__(
        self,
        title: Optional[str],
        participants: list[str],
        duration_seconds: float,
        key_topics: list[str],
        tasks: list[ExtractedTask],
        paragraph: str,
        segment_count: int,
    ) -> None:
        self.title = title
        self.participants = participants
        self.duration_seconds = duration_seconds
        self.key_topics = key_topics
        self.tasks = tasks
        self.paragraph = paragraph
        self.segment_count = segment_count

    def to_dict(self) -> dict:
        """Serialise to a dictionary."""
        return {
            "title": self.title,
            "participants": self.participants,
            "duration": format_timestamp(self.duration_seconds),
            "key_topics": self.key_topics,
            "tasks": [t.to_dict() for t in self.tasks],
            "paragraph": self.paragraph,
            "segment_count": self.segment_count,
        }

    def to_text(self) -> str:
        """Render the summary as a clean human-readable string."""
        lines: list[str] = []

        # ── Header ─────────────────────────────────────────
        lines.append("Meeting Summary")
        if self.title:
            lines.append(f"Title: {self.title}")
        lines.append("")

        # ── Participants ───────────────────────────────────
        if self.participants:
            lines.append("Participants:")
            lines.append(", ".join(self.participants))
            lines.append("")

        # ── Duration ───────────────────────────────────────
        if self.duration_seconds > 0:
            lines.append(f"Duration: {format_timestamp(self.duration_seconds)}")
            lines.append("")

        # ── Summary paragraph ──────────────────────────────
        if self.paragraph:
            lines.append("Summary:")
            lines.append(self.paragraph)
            lines.append("")

        # ── Key topics ─────────────────────────────────────
        if self.key_topics:
            lines.append("Key Topics:")
            for topic in self.key_topics:
                lines.append(f"  {topic}")
            lines.append("")

        # ── Tasks ──────────────────────────────────────────
        if self.tasks:
            lines.append("Tasks:")
            for task in self.tasks:
                deadline_str = f" (by {task.deadline})" if task.deadline else ""
                lines.append(f"  {task.task} → {task.assigned_to}{deadline_str}")
            lines.append("")

        # ── Stats ──────────────────────────────────────────
        lines.append(f"Segments: {self.segment_count} | "
                      f"Tasks: {len(self.tasks)} | "
                      f"Participants: {len(self.participants)}")

        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────
# Topic extraction
# ─────────────────────────────────────────────────────────────────

def _extract_topics(
    segments: list[dict],
    max_topics: int = 8,
    min_word_freq: int = 2,
) -> list[str]:
    """
    Extract key discussion topics from transcript segments using
    bigram and keyword frequency analysis.

    Args:
        segments: Transcript segments.
        max_topics: Maximum number of topics to return.
        min_word_freq: Minimum frequency for a bigram to qualify.

    Returns:
        List of topic strings, most frequent first.
    """
    # Collect all meaningful bigrams
    bigram_counter: Counter[str] = Counter()
    word_counter: Counter[str] = Counter()

    for seg in segments:
        text = seg.get("text", "").lower()
        words = [w for w in _WORD_RE.findall(text) if w not in _STOP_WORDS]

        for w in words:
            word_counter[w] += 1

        for i in range(len(words) - 1):
            bigram = f"{words[i]} {words[i + 1]}"
            bigram_counter[bigram] += 1

    # Combine bigrams (stronger signal) with high-frequency single words
    topics: list[str] = []

    # Top bigrams first
    for bigram, count in bigram_counter.most_common(max_topics * 2):
        if count >= min_word_freq and len(topics) < max_topics:
            # Capitalise for display
            topic = bigram.title()
            topics.append(topic)

    # Fill remaining slots with strong single keywords
    if len(topics) < max_topics:
        for word, count in word_counter.most_common(max_topics * 3):
            if count >= min_word_freq + 1 and len(topics) < max_topics:
                topic = word.capitalize()
                # Skip if already represented in a bigram
                if not any(topic.lower() in t.lower() for t in topics):
                    topics.append(topic)

    return topics[:max_topics]


# ─────────────────────────────────────────────────────────────────
# Summary paragraph generation
# ─────────────────────────────────────────────────────────────────

def _generate_paragraph(
    participants: list[str],
    topics: list[str],
    tasks: list[ExtractedTask],
    duration_seconds: float,
    title: Optional[str] = None,
) -> str:
    """
    Generate a natural-language summary paragraph.

    This is a template-based implementation. Replace with an LLM call
    (e.g. Ollama) for richer, more contextual summaries.

    Args:
        participants: Meeting participants.
        topics: Extracted key topics.
        tasks: Extracted tasks.
        duration_seconds: Meeting duration.
        title: Optional meeting title.

    Returns:
        A summary paragraph string.
    """
    parts: list[str] = []

    # Opening
    duration_str = format_timestamp(duration_seconds)
    participant_str = _format_name_list(participants)

    if title:
        parts.append(
            f"A {duration_str} meeting titled \"{title}\" was held "
            f"with {participant_str}."
        )
    else:
        parts.append(
            f"A {duration_str} meeting was held with {participant_str}."
        )

    # Topics
    if topics:
        topic_str = _format_name_list([t.lower() for t in topics[:5]])
        parts.append(f"The discussion covered {topic_str}.")

    # Tasks
    if tasks:
        task_summaries: list[str] = []
        for task in tasks[:5]:
            if task.assigned_to and task.assigned_to != "unknown":
                item = f"{task.task} (assigned to {task.assigned_to})"
            else:
                item = task.task
            if task.deadline:
                item += f" by {task.deadline}"
            task_summaries.append(item)

        if len(task_summaries) == 1:
            parts.append(f"One action item was identified: {task_summaries[0]}.")
        else:
            items_str = _format_name_list(task_summaries)
            parts.append(
                f"{len(tasks)} action items were identified, including {items_str}."
            )

    return " ".join(parts)


def _format_name_list(names: list[str]) -> str:
    """Format a list of names into natural English: 'A, B, and C'."""
    if not names:
        return "no one"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


# ─────────────────────────────────────────────────────────────────
# SummaryGenerator
# ─────────────────────────────────────────────────────────────────

class SummaryGenerator:
    """
    Analyses transcript segments and extracted tasks to produce a
    structured meeting summary.

    Output includes:
    - Summary paragraph
    - Key discussion topics
    - Detected tasks with assignees
    - Participants list

    The generator is template-based. Replace ``_generate_paragraph``
    with an LLM call for production-quality natural-language summaries.
    """

    def __init__(self, max_topics: int = 8) -> None:
        """
        Initialize the summary generator.

        Args:
            max_topics: Maximum number of key topics to extract.
        """
        self._max_topics = max_topics
        logger.info("SummaryGenerator initialized (template mode, max_topics=%d).", max_topics)

    def generate(
        self,
        segments: list[dict],
        tasks: list[ExtractedTask],
        participants: Optional[list[str]] = None,
        title: Optional[str] = None,
    ) -> str:
        """
        Generate a meeting summary.

        Args:
            segments: Transcript segments (dicts with 'speaker', 'text', 'start', 'end').
            tasks: Extracted tasks.
            participants: List of participant names. Auto-detected from segments if None.
            title: Meeting title.

        Returns:
            Formatted summary string.
        """
        result = self.generate_structured(segments, tasks, participants, title)
        summary_text = result.to_text()
        logger.info("Summary generated: %d chars, %d topics, %d tasks.",
                     len(summary_text), len(result.key_topics), len(result.tasks))
        return summary_text

    def generate_structured(
        self,
        segments: list[dict],
        tasks: list[ExtractedTask],
        participants: Optional[list[str]] = None,
        title: Optional[str] = None,
    ) -> MeetingSummary:
        """
        Generate a structured MeetingSummary object.

        Use this when you need programmatic access to summary components
        rather than just the formatted text.

        Args:
            segments: Transcript segments.
            tasks: Extracted tasks.
            participants: Participant names. Auto-detected if None.
            title: Meeting title.

        Returns:
            A MeetingSummary instance.
        """
        # ── Participants ──────────────────────────────────────────
        if participants:
            unique_participants = sorted(set(participants))
        else:
            unique_participants = sorted(set(
                seg.get("speaker", "unknown")
                for seg in segments
                if seg.get("speaker", "unknown") != "unknown"
            ))

        # ── Duration ──────────────────────────────────────────────
        duration_seconds = 0.0
        if segments:
            duration_seconds = max(seg.get("end", 0) for seg in segments)

        # ── Key topics ────────────────────────────────────────────
        key_topics = _extract_topics(segments, max_topics=self._max_topics)

        # ── Summary paragraph ─────────────────────────────────────
        paragraph = _generate_paragraph(
            participants=unique_participants,
            topics=key_topics,
            tasks=tasks,
            duration_seconds=duration_seconds,
            title=title,
        )

        return MeetingSummary(
            title=title,
            participants=unique_participants,
            duration_seconds=duration_seconds,
            key_topics=key_topics,
            tasks=tasks,
            paragraph=paragraph,
            segment_count=len(segments),
        )
