"""
MemoryLens Person Insights.

Calculates engagement metrics for each person across all meetings:

- Meetings attended
- Tasks assigned (total + completed)
- Most discussed topics (from meetings they attended)
- Speaking frequency

Usage::

    from memorylens.memory_engine.person_insights import PersonInsights

    insights = PersonInsights(db_manager)
    result = insights.get_insights(person_id=1)
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Optional

from memorylens.database.db_manager import DatabaseManager
from memorylens.database.models import ConversationSegment, Meeting, Person, Task
from memorylens.shared.logging import get_logger

logger = get_logger("memory_engine.person_insights")


class PersonInsights:
    """Calculates memory insights for a person across all meetings."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    def get_insights(self, person_id: int) -> dict:
        """
        Calculate comprehensive insights for a person.

        Args:
            person_id: Person database ID.

        Returns:
            Dict with meetings_attended, tasks_assigned, tasks_completed,
            most_discussed_topics, and engagement metrics.

        Raises:
            ValueError: If person_id not found.
        """
        with self.db.get_session() as session:
            person = session.query(Person).filter(Person.id == person_id).first()
            if not person:
                raise ValueError(f"Person id={person_id} not found.")

            name = person.name
            name_lower = name.lower()

            # ── Meetings attended ─────────────────────────────────
            all_meetings = session.query(Meeting).all()
            attended: list[dict] = []

            for m in all_meetings:
                participants = []
                if m.participants:
                    try:
                        participants = json.loads(m.participants)
                    except (json.JSONDecodeError, TypeError):
                        participants = []

                participant_names_lower = [p.lower() for p in participants]

                if name_lower in participant_names_lower:
                    attended.append({
                        "meeting_id": m.id,
                        "title": m.title or f"Meeting #{m.id}",
                        "date": m.date.isoformat() if m.date else None,
                    })

            # Also count meetings where they spoke
            spoken_meeting_ids = set(
                r[0] for r in session.query(ConversationSegment.meeting_id)
                .filter(ConversationSegment.speaker.ilike(f"%{name}%"))
                .distinct()
                .all()
            )

            # Merge—include meetings where they're a participant OR speaker
            attended_ids = {m["meeting_id"] for m in attended}
            for mid in spoken_meeting_ids:
                if mid not in attended_ids:
                    meeting = session.query(Meeting).filter(Meeting.id == mid).first()
                    if meeting:
                        attended.append({
                            "meeting_id": meeting.id,
                            "title": meeting.title or f"Meeting #{meeting.id}",
                            "date": meeting.date.isoformat() if meeting.date else None,
                        })

            # ── Tasks ─────────────────────────────────────────────
            tasks_assigned = (
                session.query(Task)
                .filter(Task.assigned_to.ilike(f"%{name}%"))
                .all()
            )

            tasks_created_by = (
                session.query(Task)
                .filter(Task.assigned_by.ilike(f"%{name}%"))
                .all()
            )

            assigned_total = len(tasks_assigned)
            completed = sum(1 for t in tasks_assigned if t.status == "completed")
            pending = sum(1 for t in tasks_assigned if t.status in ("pending", None))
            completion_rate = (completed / assigned_total * 100) if assigned_total > 0 else 0.0

            task_details = [
                {
                    "id": t.id,
                    "title": t.title,
                    "status": t.status or "pending",
                    "deadline": t.deadline,
                    "meeting_id": t.meeting_id,
                }
                for t in tasks_assigned
            ]

            # ── Topics from attended meetings ─────────────────────
            all_attended_ids = {m["meeting_id"] for m in attended}
            topic_counter: Counter = Counter()

            for m in all_meetings:
                if m.id in all_attended_ids and m.topics:
                    try:
                        topic_list = json.loads(m.topics)
                        for topic in topic_list:
                            topic_counter[topic] += 1
                    except (json.JSONDecodeError, TypeError):
                        pass

            most_discussed = [
                {"topic": topic, "count": count}
                for topic, count in topic_counter.most_common(10)
            ]

            # ── Speaking stats ────────────────────────────────────
            segments_spoken = (
                session.query(ConversationSegment)
                .filter(ConversationSegment.speaker.ilike(f"%{name}%"))
                .all()
            )

            total_speaking_time = sum(
                (s.timestamp_end - s.timestamp_start) for s in segments_spoken
            )
            total_segments = len(segments_spoken)

            # ── Build result ──────────────────────────────────────
            result = {
                "person": {
                    "id": person.id,
                    "name": person.name,
                    "email": person.email,
                },
                "meetings_attended": len(attended),
                "meetings": attended,
                "tasks_assigned": assigned_total,
                "tasks_completed": completed,
                "tasks_pending": pending,
                "completion_rate": round(completion_rate, 1),
                "tasks_created_by_person": len(tasks_created_by),
                "task_details": task_details,
                "most_discussed_topics": most_discussed,
                "speaking_stats": {
                    "total_segments": total_segments,
                    "total_speaking_time_seconds": round(total_speaking_time, 1),
                    "average_segment_duration": round(
                        total_speaking_time / total_segments, 1
                    ) if total_segments > 0 else 0.0,
                },
            }

            logger.info(
                "Insights for '%s': %d meetings, %d tasks (%d completed), %d topics.",
                name, len(attended), assigned_total, completed, len(most_discussed),
            )

            return result
