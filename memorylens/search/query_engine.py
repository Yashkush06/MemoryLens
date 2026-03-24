"""
MemoryLens Query Engine.

Searches meeting memory across **conversation segments**, **tasks**,
and **meeting summaries** to answer natural-language questions.

Search result format::

    {
        "meeting_title": "Sprint Review",
        "speaker": "Rahul",
        "timestamp": 122.5,
        "snippet": "please finish the security audit by Friday",
        "score": 0.92,
        "source": "segment"
    }

Provides two interfaces:

- ``QueryEngine`` class — full control, injectable dependencies
- ``query_memory(question)`` — standalone convenience function
"""

from __future__ import annotations

import json
import re
from typing import Optional

from memorylens.database.db_manager import DatabaseManager
from memorylens.search.semantic_search import SearchResult, SemanticSearch
from memorylens.shared.logging import get_logger

logger = get_logger("search.query_engine")


# ─────────────────────────────────────────────────────────────────
# Query parsing
# ─────────────────────────────────────────────────────────────────

_STOP_WORDS: set[str] = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "shall",
    "should", "can", "could", "may", "might", "must", "need",
    "to", "of", "in", "for", "on", "with", "at", "by", "from", "as",
    "into", "about", "between", "through", "during", "before", "after",
    "and", "but", "or", "not", "so", "if", "then", "than", "when",
    "where", "how", "what", "which", "who", "whom", "why",
    "all", "any", "some", "no", "just", "also", "very",
    "i", "me", "my", "we", "our", "you", "your", "he", "she", "it",
    "they", "them", "their", "this", "that", "show", "find", "get",
    "tell", "give", "list", "search", "query",
}

_TASK_INTENT_WORDS = {
    "task", "tasks", "assigned", "assignment", "deadline", "todo",
    "action", "item", "promise", "promised", "commit", "committed",
}
_MEETING_INTENT_WORDS = {
    "meeting", "meetings", "summary", "summaries", "discussed",
    "topics", "overview", "recap",
}
_PERSON_PATTERN = re.compile(r"\b([A-Z][a-z]{2,})\b")


class ParsedQuery:
    """Structured representation of a parsed natural-language query."""

    def __init__(
        self,
        raw: str,
        keywords: list[str],
        person_names: list[str],
        is_task_query: bool,
        is_person_query: bool,
        is_meeting_query: bool,
    ) -> None:
        self.raw = raw
        self.keywords = keywords
        self.person_names = person_names
        self.is_task_query = is_task_query
        self.is_person_query = is_person_query
        self.is_meeting_query = is_meeting_query

    def __repr__(self) -> str:
        return (
            f"<ParsedQuery(keywords={self.keywords}, "
            f"persons={self.person_names}, "
            f"task={self.is_task_query}, person={self.is_person_query}, "
            f"meeting={self.is_meeting_query})>"
        )


def _parse_query(question: str) -> ParsedQuery:
    """Parse a natural-language question into structured search parameters."""
    words = re.findall(r"\w+", question.lower())
    keywords = [w for w in words if w not in _STOP_WORDS and len(w) >= 2]

    person_matches = _PERSON_PATTERN.findall(question)
    person_names = list(dict.fromkeys(person_matches))

    words_set = set(words)
    is_task_query = bool(words_set & _TASK_INTENT_WORDS)
    is_person_query = len(person_names) > 0
    is_meeting_query = bool(words_set & _MEETING_INTENT_WORDS)

    return ParsedQuery(
        raw=question,
        keywords=keywords,
        person_names=person_names,
        is_task_query=is_task_query,
        is_person_query=is_person_query,
        is_meeting_query=is_meeting_query,
    )


# ─────────────────────────────────────────────────────────────────
# Query result
# ─────────────────────────────────────────────────────────────────

class QueryResult:
    """Structured result from a memory query."""

    def __init__(
        self,
        question: str,
        answer: str,
        results: list[dict],
        total_results: int,
    ) -> None:
        self.question = question
        self.answer = answer
        self.results = results
        self.total_results = total_results

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "answer": self.answer,
            "results": self.results,
            "total_results": self.total_results,
        }


# ─────────────────────────────────────────────────────────────────
# QueryEngine
# ─────────────────────────────────────────────────────────────────

class QueryEngine:
    """
    High-level query engine for searching meeting memory.

    Searches across three sources:
        1. **Conversation segments** — transcript text
        2. **Tasks** — action items with assignees
        3. **Meeting summaries** — generated summaries and detected topics

    Results are ranked by relevance score and include meeting title,
    speaker, timestamp, and a conversation snippet.
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        semantic_search: Optional[SemanticSearch] = None,
    ) -> None:
        self.db = db_manager
        self.semantic = semantic_search or SemanticSearch()

        # Cache meeting titles for result enrichment
        self._meeting_cache: dict[int, str] = {}

        logger.info("QueryEngine initialized.")

    # ─── Main entry point ─────────────────────────────────────────

    def query_memory(self, question: str, limit: int = 10) -> QueryResult:
        """
        Search meeting memory to answer a natural-language question.

        Args:
            question: Natural-language question.
            limit: Maximum total results.

        Returns:
            QueryResult with answer text and ranked results.
        """
        logger.info("query_memory: '%s'", question[:80])
        parsed = _parse_query(question)
        logger.info("Parsed → %s", parsed)

        # Search all sources
        segment_results = self._search_segments(parsed, limit=limit)
        task_results = self._search_tasks(parsed, limit=limit)
        summary_results = self._search_summaries(parsed, limit=limit)

        # Merge and rank
        all_results = segment_results + task_results + summary_results
        all_results.sort(key=lambda r: r["score"], reverse=True)
        ranked = all_results[:limit]

        # Enrich with meeting titles
        self._enrich_meeting_titles(ranked)

        # Generate answer
        answer = self._generate_answer(parsed, ranked)

        logger.info(
            "query_memory: %d results (%d segments, %d tasks, %d summaries).",
            len(ranked), len(segment_results), len(task_results), len(summary_results),
        )

        return QueryResult(
            question=question,
            answer=answer,
            results=ranked,
            total_results=len(ranked),
        )

    # ─── Segment search ───────────────────────────────────────────

    def _search_segments(self, parsed: ParsedQuery, limit: int = 10) -> list[dict]:
        """Search conversation segments by keyword and speaker match."""
        results_map: dict[int, dict] = {}

        for keyword in parsed.keywords:
            matches = self.db.search_segments(keyword, limit=limit)
            for seg in matches:
                if seg.id not in results_map:
                    results_map[seg.id] = {
                        "source": "segment",
                        "source_id": seg.id,
                        "meeting_id": seg.meeting_id,
                        "meeting_title": "",
                        "speaker": seg.speaker,
                        "timestamp": seg.timestamp_start,
                        "timestamp_end": seg.timestamp_end,
                        "snippet": self._make_snippet(seg.text),
                        "score": 0.0,
                    }
                results_map[seg.id]["score"] += 1.0

        for name in parsed.person_names:
            matches = self.db.search_segments(name, limit=limit)
            for seg in matches:
                if seg.id not in results_map:
                    results_map[seg.id] = {
                        "source": "segment",
                        "source_id": seg.id,
                        "meeting_id": seg.meeting_id,
                        "meeting_title": "",
                        "speaker": seg.speaker,
                        "timestamp": seg.timestamp_start,
                        "timestamp_end": seg.timestamp_end,
                        "snippet": self._make_snippet(seg.text),
                        "score": 0.0,
                    }
                results_map[seg.id]["score"] += 2.0
                if seg.speaker and seg.speaker.lower() == name.lower():
                    results_map[seg.id]["score"] += 1.5

        # Normalize scores
        if results_map:
            max_score = max(r["score"] for r in results_map.values())
            if max_score > 0:
                for r in results_map.values():
                    r["score"] = round(r["score"] / max_score, 4)

        results = sorted(results_map.values(), key=lambda r: r["score"], reverse=True)
        return results[:limit]

    # ─── Task search ──────────────────────────────────────────────

    def _search_tasks(self, parsed: ParsedQuery, limit: int = 10) -> list[dict]:
        """Search tasks by title keywords and assignee/assigner names."""
        all_tasks = self.db.list_tasks(limit=500)
        if not all_tasks:
            return []

        scored: list[dict] = []

        for task in all_tasks:
            score = 0.0
            title_lower = (task.title or "").lower()
            assigned_to_lower = (task.assigned_to or "").lower()
            assigned_by_lower = (task.assigned_by or "").lower()

            for kw in parsed.keywords:
                if kw in title_lower:
                    score += 2.0

            for name in parsed.person_names:
                name_lower = name.lower()
                if name_lower == assigned_to_lower:
                    score += 3.0
                elif name_lower == assigned_by_lower:
                    score += 2.5
                elif name_lower in title_lower:
                    score += 1.5

            if parsed.is_task_query and score > 0:
                score += 1.0

            if score > 0:
                snippet = task.title or ""
                if task.assigned_to:
                    snippet += f" (assigned to {task.assigned_to})"
                if task.deadline:
                    snippet += f" — due {task.deadline}"

                scored.append({
                    "source": "task",
                    "source_id": task.id,
                    "meeting_id": task.meeting_id,
                    "meeting_title": "",
                    "speaker": task.assigned_to or task.assigned_by or "unknown",
                    "timestamp": None,
                    "timestamp_end": None,
                    "snippet": snippet,
                    "score": score,
                    "assigned_to": task.assigned_to,
                    "assigned_by": task.assigned_by,
                    "deadline": task.deadline,
                    "status": task.status,
                })

        # Normalize scores
        if scored:
            max_score = max(r["score"] for r in scored)
            if max_score > 0:
                for r in scored:
                    r["score"] = round(r["score"] / max_score, 4)

        scored.sort(key=lambda r: r["score"], reverse=True)
        return scored[:limit]

    # ─── Summary search ──────────────────────────────────────────

    def _search_summaries(self, parsed: ParsedQuery, limit: int = 10) -> list[dict]:
        """Search meeting summaries and topics."""
        all_meetings = self.db.list_meetings(limit=200)
        if not all_meetings:
            return []

        scored: list[dict] = []

        for meeting in all_meetings:
            score = 0.0
            summary_lower = (meeting.summary or "").lower()
            title_lower = (meeting.title or "").lower()

            # Parse topics from JSON
            topics_str = ""
            if meeting.topics:
                try:
                    topic_list = json.loads(meeting.topics)
                    topics_str = " ".join(topic_list).lower()
                except (json.JSONDecodeError, TypeError):
                    topics_str = (meeting.topics or "").lower()

            searchable = f"{summary_lower} {title_lower} {topics_str}"

            for kw in parsed.keywords:
                if kw in searchable:
                    score += 1.0
                # Topic match gets extra boost
                if kw in topics_str:
                    score += 1.5

            for name in parsed.person_names:
                if name.lower() in searchable:
                    score += 2.0

            if parsed.is_meeting_query and score > 0:
                score += 1.0

            if score > 0:
                # Create snippet from summary
                snippet = self._make_snippet(meeting.summary or meeting.title or "", max_length=200)

                # Parse participants
                participants = []
                if meeting.participants:
                    try:
                        participants = json.loads(meeting.participants)
                    except (json.JSONDecodeError, TypeError):
                        pass

                scored.append({
                    "source": "summary",
                    "source_id": meeting.id,
                    "meeting_id": meeting.id,
                    "meeting_title": meeting.title or f"Meeting #{meeting.id}",
                    "speaker": ", ".join(participants[:3]) if participants else "unknown",
                    "timestamp": None,
                    "timestamp_end": None,
                    "snippet": snippet,
                    "score": score,
                    "topics": topics_str,
                })

        # Normalize
        if scored:
            max_score = max(r["score"] for r in scored)
            if max_score > 0:
                for r in scored:
                    r["score"] = round(r["score"] / max_score, 4)

        scored.sort(key=lambda r: r["score"], reverse=True)
        return scored[:limit]

    # ─── Result enrichment ────────────────────────────────────────

    def _enrich_meeting_titles(self, results: list[dict]) -> None:
        """Add meeting titles to results that are missing them."""
        meeting_ids_needed = {
            r["meeting_id"] for r in results
            if r.get("meeting_id") and not r.get("meeting_title")
        }

        for mid in meeting_ids_needed:
            if mid not in self._meeting_cache:
                meeting = self.db.get_meeting(mid)
                if meeting:
                    self._meeting_cache[mid] = meeting.title or f"Meeting #{mid}"
                else:
                    self._meeting_cache[mid] = f"Meeting #{mid}"

        for r in results:
            if not r.get("meeting_title") and r.get("meeting_id"):
                r["meeting_title"] = self._meeting_cache.get(
                    r["meeting_id"], f"Meeting #{r['meeting_id']}"
                )

    # ─── Answer generation ────────────────────────────────────────

    def _generate_answer(
        self,
        parsed: ParsedQuery,
        results: list[dict],
    ) -> str:
        """Generate a natural-language answer from ranked results."""
        if not results:
            return f'No results found for: "{parsed.raw}"'

        parts: list[str] = []

        for result in results[:5]:
            source = result.get("source", "")
            snippet = result.get("snippet", "")
            speaker = result.get("speaker", "unknown")
            meeting_title = result.get("meeting_title", "")
            score = result.get("score", 0)

            if source == "task":
                parts.append(f"[Task] {snippet}")
            elif source == "summary":
                prefix = f"[{meeting_title}] " if meeting_title else ""
                parts.append(f"{prefix}{snippet}")
            else:
                prefix = f"{speaker}: " if speaker != "unknown" else ""
                text = snippet[:150] + "..." if len(snippet) > 150 else snippet
                parts.append(f'{prefix}"{text}"')

        # Header
        if parsed.person_names:
            person_str = " and ".join(parsed.person_names)
            header = f"Here's what I found about {person_str}:"
        elif parsed.is_task_query:
            header = "Here are the relevant tasks:"
        elif parsed.is_meeting_query:
            header = "Here are the relevant meetings:"
        else:
            header = "Here's what I found:"

        return header + "\n" + "\n".join(f"  • {p}" for p in parts)

    # ─── Index management ─────────────────────────────────────────

    def rebuild_index(self) -> dict[str, int]:
        """
        Rebuild the full semantic search index from the database.

        Returns:
            Dict with counts per source type.
        """
        logger.info("Rebuilding semantic search index...")
        self.semantic.clear_index()

        # Index segments
        all_segments = self.db.search_segments("", limit=10000)
        for seg in all_segments:
            self.semantic.index_segment(
                segment_id=seg.id,
                text=seg.text,
                metadata={
                    "speaker": seg.speaker,
                    "meeting_id": seg.meeting_id,
                    "start": seg.timestamp_start,
                    "end": seg.timestamp_end,
                },
            )

        # Index tasks
        all_tasks = self.db.list_tasks(limit=5000)
        for task in all_tasks:
            text = f"{task.title} assigned to {task.assigned_to}" if task.assigned_to else task.title
            self.semantic.index_task(
                task_id=task.id,
                text=text or "",
                metadata={
                    "meeting_id": task.meeting_id,
                    "assigned_to": task.assigned_to,
                    "assigned_by": task.assigned_by,
                    "deadline": task.deadline,
                },
            )

        # Index summaries
        all_meetings = self.db.list_meetings(limit=1000)
        for m in all_meetings:
            summary = m.summary or ""
            if summary:
                self.semantic.index_summary(
                    meeting_id=m.id,
                    text=summary,
                    metadata={
                        "title": m.title,
                        "participants": m.participants,
                        "topics": m.topics,
                    },
                )

        stats = self.semantic.index_stats
        logger.info("Index rebuilt: %s", stats)
        return stats

    # ─── Helpers ──────────────────────────────────────────────────

    @staticmethod
    def _make_snippet(text: str, max_length: int = 150) -> str:
        """Truncate text to a readable snippet."""
        text = text.strip()
        if len(text) <= max_length:
            return text
        return text[:max_length].rsplit(" ", 1)[0] + "..."


# ─────────────────────────────────────────────────────────────────
# Standalone convenience function
# ─────────────────────────────────────────────────────────────────

def query_memory(question: str, limit: int = 10) -> dict:
    """
    Search meeting memory — standalone entry point.

    Args:
        question: Natural-language question.
        limit: Maximum results.

    Returns:
        Dict with ``question``, ``answer``, ``results``, ``total_results``.

    Example::

        result = query_memory("What did Rahul promise last week?")
        for r in result["results"]:
            print(f"[{r['source']}] {r['meeting_title']} | {r['speaker']}: {r['snippet']}")
    """
    db = DatabaseManager()
    db.init_db()
    engine = QueryEngine(db_manager=db)
    result = engine.query_memory(question, limit=limit)
    return result.to_dict()
