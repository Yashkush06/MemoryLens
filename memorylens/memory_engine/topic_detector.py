"""
MemoryLens Topic Detector.

Extracts key discussion topics from meeting transcripts using keyword
frequency analysis and co-occurrence clustering.

Pipeline::

    transcript segments
        ↓  tokenize + remove stop words
        ↓  count unigrams and bigrams
        ↓  score by frequency × specificity
        ↓  cluster related terms
        ↓  rank and format
        ↓
    ["API optimization", "security audit", "UI redesign"]

Usage::

    from memorylens.memory_engine.topic_detector import TopicDetector

    detector = TopicDetector()
    topics = detector.detect(segments)
    # ["API optimization", "security audit", "UI redesign"]
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Optional

from memorylens.shared.logging import get_logger

logger = get_logger("memory_engine.topic_detector")


# ─────────────────────────────────────────────────────────────────
# Stop words
# ─────────────────────────────────────────────────────────────────

_STOP_WORDS: set[str] = {
    "i", "me", "my", "we", "our", "you", "your", "he", "she", "it",
    "they", "them", "this", "that", "these", "those", "the", "a", "an",
    "is", "are", "was", "were", "be", "been", "being", "have", "has",
    "had", "do", "does", "did", "will", "would", "shall", "should",
    "can", "could", "may", "might", "must", "need",
    "to", "of", "in", "for", "on", "with", "at", "by", "from", "as",
    "into", "about", "between", "through", "during", "before", "after",
    "and", "but", "or", "not", "so", "if", "then", "than", "when",
    "while", "where", "how", "what", "which", "who", "whom", "why",
    "all", "each", "every", "some", "any", "no", "just", "also",
    "very", "really", "actually", "like", "think", "know", "want",
    "going", "get", "got", "let", "make", "sure", "please", "ok",
    "okay", "yeah", "yes", "right", "well", "thing", "things", "way",
    "much", "many", "more", "most", "other", "up", "out", "now",
    "here", "there", "its", "one", "two", "still", "even", "over",
    "said", "only", "see", "look", "come", "take", "put", "give",
    "use", "work", "go", "say", "tell", "talk", "call", "done",
    "something", "someone", "anything", "everyone", "everything",
    "kind", "sort", "bit", "lot", "basically", "maybe", "probably",
    "guess", "mean", "point", "part", "end", "start", "time",
}

_WORD_RE = re.compile(r"[a-zA-Z]{3,}")


# ─────────────────────────────────────────────────────────────────
# Topic detection
# ─────────────────────────────────────────────────────────────────

class TopicDetector:
    """
    Extracts key discussion topics from transcript segments using
    keyword frequency, bigram analysis, and co-occurrence clustering.
    """

    def __init__(
        self,
        max_topics: int = 10,
        min_frequency: int = 2,
        bigram_boost: float = 1.5,
    ) -> None:
        """
        Args:
            max_topics: Maximum number of topics to return.
            min_frequency: Minimum occurrence count to consider a term.
            bigram_boost: Score multiplier for bigram phrases (multi-word topics).
        """
        self.max_topics = max_topics
        self.min_frequency = min_frequency
        self.bigram_boost = bigram_boost
        logger.info(
            "TopicDetector initialized (max=%d, min_freq=%d, bigram_boost=%.1f).",
            max_topics, min_frequency, bigram_boost,
        )

    def detect(
        self,
        segments: list,
        max_topics: Optional[int] = None,
    ) -> list[str]:
        """
        Detect key topics from transcript segments.

        Args:
            segments: List of TranscriptSegment objects or dicts with ``text``.
            max_topics: Override the default max topic count.

        Returns:
            List of topic strings, ranked by relevance.
        """
        limit = max_topics or self.max_topics

        # Extract all text
        texts = self._extract_texts(segments)
        if not texts:
            logger.info("No text to extract topics from.")
            return []

        full_text = " ".join(texts)

        # Tokenize
        words = self._tokenize(full_text)
        if not words:
            return []

        # Count unigrams and bigrams
        unigram_counts = self._count_unigrams(words)
        bigram_counts = self._count_bigrams(words)

        # Score and rank
        scored = self._score_topics(unigram_counts, bigram_counts, len(words))

        # Cluster related terms (merge overlapping topics)
        topics = self._cluster_and_format(scored, limit)

        logger.info(
            "Detected %d topics from %d segments: %s",
            len(topics), len(segments), topics,
        )

        return topics

    # ─── Text extraction ──────────────────────────────────────────

    @staticmethod
    def _extract_texts(segments: list) -> list[str]:
        """Extract text from segments (supports objects and dicts)."""
        texts = []
        for seg in segments:
            if hasattr(seg, "text"):
                text = seg.text
            elif isinstance(seg, dict):
                text = seg.get("text", "")
            else:
                text = str(seg)
            if text and text.strip():
                texts.append(text.strip())
        return texts

    # ─── Tokenization ─────────────────────────────────────────────

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        """Tokenize text into lowercase words, removing stop words."""
        words = _WORD_RE.findall(text.lower())
        return [w for w in words if w not in _STOP_WORDS]

    # ─── Counting ─────────────────────────────────────────────────

    def _count_unigrams(self, words: list[str]) -> Counter:
        """Count single-word frequencies."""
        counts = Counter(words)
        return Counter({w: c for w, c in counts.items() if c >= self.min_frequency})

    def _count_bigrams(self, words: list[str]) -> Counter:
        """Count two-word phrase frequencies."""
        bigrams = [f"{words[i]} {words[i+1]}" for i in range(len(words) - 1)]
        counts = Counter(bigrams)
        return Counter({b: c for b, c in counts.items() if c >= self.min_frequency})

    # ─── Scoring ──────────────────────────────────────────────────

    def _score_topics(
        self,
        unigrams: Counter,
        bigrams: Counter,
        total_words: int,
    ) -> list[tuple[str, float]]:
        """
        Score topic candidates by frequency and specificity.

        Bigrams get a boost because multi-word phrases are more specific
        (e.g., "security audit" > "security" alone).
        """
        scored: dict[str, float] = {}

        # Score unigrams: frequency / total * 100
        for word, count in unigrams.items():
            score = (count / total_words) * 100
            scored[word] = score

        # Score bigrams: frequency * boost / total * 100
        for bigram, count in bigrams.items():
            score = (count / total_words) * 100 * self.bigram_boost
            scored[bigram] = score

        # Sort by score descending
        ranked = sorted(scored.items(), key=lambda x: x[1], reverse=True)
        return ranked

    # ─── Clustering ───────────────────────────────────────────────

    def _cluster_and_format(
        self,
        scored: list[tuple[str, float]],
        limit: int,
    ) -> list[str]:
        """
        Cluster related terms and format final topic list.

        If a bigram contains a unigram that's also ranked, the bigram
        wins and the unigram is suppressed (e.g., "security audit"
        absorbs standalone "security" and "audit").
        """
        selected: list[str] = []
        suppressed: set[str] = set()

        for term, score in scored:
            if term in suppressed:
                continue

            if len(selected) >= limit:
                break

            # If this is a bigram, suppress its component unigrams
            parts = term.split()
            if len(parts) == 2:
                suppressed.add(parts[0])
                suppressed.add(parts[1])

            selected.append(self._format_topic(term))

        return selected

    @staticmethod
    def _format_topic(term: str) -> str:
        """Capitalize topic for display (API optimization, not api optimization)."""
        words = term.split()
        # Capitalize first word, keep rest lowercase unless it's an acronym
        formatted = []
        for i, w in enumerate(words):
            if w.isupper() or (len(w) <= 4 and w.upper() == w):
                formatted.append(w.upper())
            elif i == 0:
                formatted.append(w.capitalize())
            else:
                formatted.append(w)
        return " ".join(formatted)


# ─────────────────────────────────────────────────────────────────
# Standalone function
# ─────────────────────────────────────────────────────────────────

def detect_topics(
    segments: list,
    max_topics: int = 10,
) -> list[str]:
    """
    Detect topics from transcript segments — standalone entry point.

    Args:
        segments: Transcript segments (objects or dicts).
        max_topics: Maximum topics to return.

    Returns:
        List of topic strings.

    Example::

        from memorylens.memory_engine.topic_detector import detect_topics

        topics = detect_topics(segments)
        # ["API optimization", "Security audit", "UI redesign"]
    """
    detector = TopicDetector(max_topics=max_topics)
    return detector.detect(segments)
