"""
MemoryLens Semantic Search Engine.

Multi-source search across conversation segments, tasks, and meeting
summaries. Uses placeholder embeddings (swap for sentence-transformers
in production).

Indexable sources:
    - **segments** — conversation transcript segments
    - **tasks** — extracted action items
    - **summaries** — meeting summaries and topics

Each search result includes:
    - ``meeting_title`` — title of the source meeting
    - ``speaker`` — who said it (segments) or assignee (tasks)
    - ``timestamp`` — start time of the segment
    - ``snippet`` — relevant text excerpt
    - ``score`` — relevance score (0.0 – 1.0)
    - ``source`` — "segment", "task", or "summary"
"""

from __future__ import annotations

import hashlib
import math
from typing import Optional

from memorylens.shared.logging import get_logger

logger = get_logger("search.semantic_search")


# ─────────────────────────────────────────────────────────────────
# Embedding functions
# ─────────────────────────────────────────────────────────────────

def placeholder_embed(text: str, dimensions: int = 64) -> list[float]:
    """
    Deterministic hash-based pseudo-embedding.

    Replace with a real model (e.g., sentence-transformers) for
    production-quality semantic search.
    """
    text_lower = text.lower().strip()
    hash_bytes = hashlib.sha256(text_lower.encode("utf-8")).digest()

    embedding: list[float] = []
    for i in range(dimensions):
        byte_idx = i % len(hash_bytes)
        value = (hash_bytes[byte_idx] / 255.0) * 2 - 1
        variation = math.sin(i * 0.1) * 0.1
        embedding.append(value + variation)

    magnitude = math.sqrt(sum(v * v for v in embedding))
    if magnitude > 0:
        embedding = [v / magnitude for v in embedding]

    return embedding


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Cosine similarity between two vectors."""
    if len(vec_a) != len(vec_b):
        raise ValueError("Vectors must have the same dimensions.")

    dot_product = sum(a * b for a, b in zip(vec_a, vec_b))
    magnitude_a = math.sqrt(sum(a * a for a in vec_a))
    magnitude_b = math.sqrt(sum(b * b for b in vec_b))

    if magnitude_a == 0 or magnitude_b == 0:
        return 0.0

    return dot_product / (magnitude_a * magnitude_b)


# ─────────────────────────────────────────────────────────────────
# Search result
# ─────────────────────────────────────────────────────────────────

class SearchResult:
    """
    A single search result with unified format across all sources.

    Every result includes meeting_title, speaker, timestamp, snippet,
    score, and source type — regardless of whether it came from a
    segment, task, or summary.
    """

    def __init__(
        self,
        meeting_title: str = "",
        meeting_id: Optional[int] = None,
        speaker: str = "unknown",
        timestamp: Optional[float] = None,
        timestamp_end: Optional[float] = None,
        snippet: str = "",
        score: float = 0.0,
        source: str = "segment",
        source_id: Optional[int] = None,
        metadata: Optional[dict] = None,
    ) -> None:
        self.meeting_title = meeting_title
        self.meeting_id = meeting_id
        self.speaker = speaker
        self.timestamp = timestamp
        self.timestamp_end = timestamp_end
        self.snippet = snippet
        self.score = score
        self.source = source
        self.source_id = source_id
        self.metadata = metadata or {}

    def to_dict(self) -> dict:
        return {
            "meeting_title": self.meeting_title,
            "meeting_id": self.meeting_id,
            "speaker": self.speaker,
            "timestamp": self.timestamp,
            "timestamp_end": self.timestamp_end,
            "snippet": self.snippet,
            "score": round(self.score, 4),
            "source": self.source,
            "source_id": self.source_id,
        }


# ─────────────────────────────────────────────────────────────────
# SemanticSearch — multi-source
# ─────────────────────────────────────────────────────────────────

class SemanticSearch:
    """
    Multi-source semantic search engine.

    Indexes and searches across three content types:

    - **segments** — conversation transcript segments
    - **tasks** — extracted action items
    - **summaries** — meeting summaries and topics
    """

    def __init__(self, embed_fn=None) -> None:
        self.embed_fn = embed_fn or placeholder_embed
        self._segment_index: list[dict] = []
        self._task_index: list[dict] = []
        self._summary_index: list[dict] = []
        logger.info("SemanticSearch initialized (multi-source).")

    # ─── Indexing: segments ───────────────────────────────────────

    def index_segment(
        self,
        segment_id: int,
        text: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Index a conversation segment."""
        self._segment_index.append({
            "id": segment_id,
            "text": text,
            "embedding": self.embed_fn(text),
            "metadata": metadata or {},
        })

    def index_segments(self, segments: list[dict]) -> None:
        """Bulk-index conversation segments."""
        for seg in segments:
            self.index_segment(
                segment_id=seg.get("id", 0),
                text=seg["text"],
                metadata={k: v for k, v in seg.items() if k not in ("id", "text")},
            )
        logger.info("Indexed %d segments.", len(segments))

    # ─── Indexing: tasks ──────────────────────────────────────────

    def index_task(
        self,
        task_id: int,
        text: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Index a task."""
        self._task_index.append({
            "id": task_id,
            "text": text,
            "embedding": self.embed_fn(text),
            "metadata": metadata or {},
        })

    def index_tasks(self, tasks: list[dict]) -> None:
        """Bulk-index tasks."""
        for task in tasks:
            title = task.get("title", "")
            assigned_to = task.get("assigned_to", "")
            text = f"{title} assigned to {assigned_to}" if assigned_to else title
            self.index_task(
                task_id=task.get("id", 0),
                text=text,
                metadata={k: v for k, v in task.items() if k not in ("id",)},
            )
        logger.info("Indexed %d tasks.", len(tasks))

    # ─── Indexing: summaries ──────────────────────────────────────

    def index_summary(
        self,
        meeting_id: int,
        text: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Index a meeting summary."""
        self._summary_index.append({
            "id": meeting_id,
            "text": text,
            "embedding": self.embed_fn(text),
            "metadata": metadata or {},
        })

    def index_summaries(self, meetings: list[dict]) -> None:
        """Bulk-index meeting summaries."""
        for m in meetings:
            summary = m.get("summary", "")
            topics = m.get("topics", "")
            text = f"{summary} {topics}".strip()
            if text:
                self.index_summary(
                    meeting_id=m.get("id", 0),
                    text=text,
                    metadata={k: v for k, v in m.items() if k not in ("id", "summary")},
                )
        logger.info("Indexed %d summaries.", len(meetings))

    # ─── Search: individual sources ───────────────────────────────

    def _search_index(
        self,
        index: list[dict],
        query: str,
        top_k: int = 5,
    ) -> list[tuple[float, dict]]:
        """Search a single index, returning (score, entry) tuples."""
        if not index:
            return []

        query_embedding = self.embed_fn(query)
        scored = []
        for entry in index:
            score = cosine_similarity(query_embedding, entry["embedding"])
            scored.append((score, entry))

        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:top_k]

    def search_segments(self, query: str, top_k: int = 5) -> list[dict]:
        """Search conversation segments."""
        results = self._search_index(self._segment_index, query, top_k)
        return [
            {"id": e["id"], "text": e["text"], "score": round(s, 4), "metadata": e["metadata"], "source": "segment"}
            for s, e in results
        ]

    def search_tasks(self, query: str, top_k: int = 5) -> list[dict]:
        """Search tasks."""
        results = self._search_index(self._task_index, query, top_k)
        return [
            {"id": e["id"], "text": e["text"], "score": round(s, 4), "metadata": e["metadata"], "source": "task"}
            for s, e in results
        ]

    def search_summaries(self, query: str, top_k: int = 5) -> list[dict]:
        """Search meeting summaries."""
        results = self._search_index(self._summary_index, query, top_k)
        return [
            {"id": e["id"], "text": e["text"], "score": round(s, 4), "metadata": e["metadata"], "source": "summary"}
            for s, e in results
        ]

    # ─── Search: unified multi-source ─────────────────────────────

    def search(self, query: str, top_k: int = 10) -> list[dict]:
        """
        Search across all sources and return merged ranked results.

        Args:
            query: Search query text.
            top_k: Total results to return across all sources.

        Returns:
            List of result dicts sorted by score descending.
        """
        all_results: list[tuple[float, dict]] = []

        # Search each index
        for idx, source_name in [
            (self._segment_index, "segment"),
            (self._task_index, "task"),
            (self._summary_index, "summary"),
        ]:
            if not idx:
                continue
            query_embedding = self.embed_fn(query)
            for entry in idx:
                score = cosine_similarity(query_embedding, entry["embedding"])
                all_results.append((score, {
                    "id": entry["id"],
                    "text": entry["text"],
                    "score": round(score, 4),
                    "metadata": entry["metadata"],
                    "source": source_name,
                }))

        all_results.sort(key=lambda x: x[0], reverse=True)

        results = [r[1] for r in all_results[:top_k]]
        logger.info("Multi-source search for '%s': %d results.", query[:50], len(results))
        return results

    # ─── Management ───────────────────────────────────────────────

    @property
    def index_size(self) -> int:
        """Total indexed items across all sources."""
        return len(self._segment_index) + len(self._task_index) + len(self._summary_index)

    @property
    def index_stats(self) -> dict[str, int]:
        """Per-source index counts."""
        return {
            "segments": len(self._segment_index),
            "tasks": len(self._task_index),
            "summaries": len(self._summary_index),
        }

    def clear_index(self) -> None:
        """Clear all indexes."""
        self._segment_index.clear()
        self._task_index.clear()
        self._summary_index.clear()
        logger.info("All search indexes cleared.")
