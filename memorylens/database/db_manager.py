"""
MemoryLens Database Manager.

Handles database initialization, session management, and CRUD operations.
Supports multi-tenant data isolation via user_id filtering.

Helper functions for the meeting processing pipeline:
- ``create_person_if_missing(name)`` — upsert-safe person creation
- ``store_meeting(...)`` — create or update a meeting with all metadata
- ``store_conversation_segment(...)`` — link a segment to a meeting
- ``store_task(...)`` — link a task to a meeting and resolve person IDs
"""

from contextlib import contextmanager
from datetime import datetime
from typing import Generator, Optional

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from memorylens.config.settings import settings
from memorylens.database.models import (
    Base,
    ConversationSegment,
    Meeting,
    Person,
    Task,
    User,
    VoiceProfile,
)
from memorylens.shared.logging import get_logger

logger = get_logger("database.db_manager")


class DatabaseManager:
    """Manages all database operations for MemoryLens."""

    def __init__(self, database_url: Optional[str] = None) -> None:
        """
        Initialize the database manager.

        Args:
            database_url: SQLAlchemy database URL. Defaults to settings.
        """
        self._database_url = database_url or settings.database_url
        self._engine = create_engine(
            self._database_url,
            echo=False,
            connect_args={"check_same_thread": False},  # SQLite-specific
        )
        self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)
        logger.info("DatabaseManager initialized with URL: %s", self._database_url)

    def init_db(self) -> None:
        """Create all database tables if they do not exist."""
        Base.metadata.create_all(self._engine)
        logger.info("Database tables created/verified.")

    @contextmanager
    def get_session(self) -> Generator[Session, None, None]:
        """
        Provide a transactional database session.

        Yields:
            A SQLAlchemy Session instance.
        """
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # ─────────────────────────────────────────────────────────────
    # User helpers (SaaS auth)
    # ─────────────────────────────────────────────────────────────

    def create_user(self, name: str, email: str, hashed_password: str) -> User:
        """Create a new user account."""
        with self.get_session() as session:
            user = User(name=name, email=email.lower().strip(), hashed_password=hashed_password)
            session.add(user)
            session.flush()
            logger.info("Created user: id=%d, email='%s'", user.id, user.email)
            return user

    def get_user_by_email(self, email: str) -> Optional[User]:
        """Find a user by email (case-insensitive)."""
        with self.get_session() as session:
            return session.query(User).filter(User.email == email.lower().strip()).first()

    def get_user_by_id(self, user_id: int) -> Optional[User]:
        """Find a user by ID."""
        with self.get_session() as session:
            return session.query(User).filter(User.id == user_id).first()

    # ─────────────────────────────────────────────────────────────
    # Person helpers
    # ─────────────────────────────────────────────────────────────

    def create_person_if_missing(
        self,
        name: str,
        email: Optional[str] = None,
        user_id: Optional[int] = None,
        session: Optional[Session] = None,
    ) -> Person:
        """
        Return an existing Person or create a new one — duplicate-safe.

        The lookup is done by **case-insensitive name match** within a
        single session/transaction to avoid race conditions.

        Args:
            name: The person's display name.
            email: Optional email address.
            user_id: Owner user ID for multi-tenant isolation.
            session: An existing session to reuse (for transactional batches).

        Returns:
            The existing or newly created Person.
        """
        def _upsert(s: Session) -> Person:
            query = s.query(Person).filter(Person.name.ilike(name.strip()))
            if user_id is not None:
                query = query.filter(Person.user_id == user_id)
            person = query.first()
            if person is not None:
                logger.debug("Person already exists: id=%d, name='%s'", person.id, person.name)
                return person

            person = Person(name=name.strip(), email=email, user_id=user_id)
            s.add(person)
            s.flush()
            logger.info("Created new person: id=%d, name='%s'", person.id, person.name)
            return person

        if session is not None:
            return _upsert(session)

        with self.get_session() as s:
            return _upsert(s)

    # ─────────────────────────────────────────────────────────────
    # Meeting helpers
    # ─────────────────────────────────────────────────────────────

    def store_meeting(
        self,
        title: Optional[str] = None,
        audio_path: Optional[str] = None,
        participants: Optional[str] = None,
        summary: Optional[str] = None,
        topics: Optional[str] = None,
        status: str = "completed",
        meeting_id: Optional[int] = None,
        user_id: Optional[int] = None,
        session: Optional[Session] = None,
    ) -> Meeting:
        """
        Create a new meeting or update an existing one.

        When ``meeting_id`` is provided, the existing record is updated.
        Otherwise a new meeting is inserted.

        Args:
            title: Meeting title.
            audio_path: Path to the audio file.
            participants: JSON-encoded participant list.
            summary: Generated meeting summary.
            status: Meeting status (recording | processing | completed).
            meeting_id: Existing meeting id to update (None → create new).
            user_id: Owner user ID for multi-tenant isolation.
            session: An existing session to reuse.

        Returns:
            The Meeting ORM object (with ``id`` populated).
        """
        def _store(s: Session) -> Meeting:
            if meeting_id is not None:
                meeting = s.query(Meeting).filter(Meeting.id == meeting_id).first()
                if meeting is None:
                    raise ValueError(f"Meeting id={meeting_id} not found.")

                # Update fields
                if title is not None:
                    meeting.title = title
                if audio_path is not None:
                    meeting.audio_path = audio_path
                if participants is not None:
                    meeting.participants = participants
                if summary is not None:
                    meeting.summary = summary
                if topics is not None:
                    meeting.topics = topics
                meeting.status = status
                s.flush()
                logger.info("Updated meeting: id=%d, status='%s'", meeting.id, status)
                return meeting

            # Create new
            meeting = Meeting(
                title=title,
                date=datetime.utcnow(),
                audio_path=audio_path,
                participants=participants,
                summary=summary,
                topics=topics,
                status=status,
                user_id=user_id,
            )
            s.add(meeting)
            s.flush()
            logger.info("Created meeting: id=%d, title='%s'", meeting.id, meeting.title)
            return meeting

        if session is not None:
            return _store(session)

        with self.get_session() as s:
            return _store(s)

    # ─────────────────────────────────────────────────────────────
    # Conversation segment helpers
    # ─────────────────────────────────────────────────────────────

    def store_conversation_segment(
        self,
        meeting_id: int,
        speaker: str,
        timestamp_start: float,
        timestamp_end: float,
        text: str,
        embedding: Optional[str] = None,
        session: Optional[Session] = None,
    ) -> ConversationSegment:
        """
        Store a single conversation segment linked to a meeting.

        Args:
            meeting_id: The meeting this segment belongs to.
            speaker: Speaker name.
            timestamp_start: Start time in seconds.
            timestamp_end: End time in seconds.
            text: The spoken text.
            embedding: Optional JSON-encoded embedding vector.
            session: An existing session to reuse.

        Returns:
            The created ConversationSegment.
        """
        def _store(s: Session) -> ConversationSegment:
            segment = ConversationSegment(
                meeting_id=meeting_id,
                speaker=speaker,
                timestamp_start=timestamp_start,
                timestamp_end=timestamp_end,
                text=text,
                embedding=embedding,
            )
            s.add(segment)
            s.flush()
            return segment

        if session is not None:
            return _store(session)

        with self.get_session() as s:
            return _store(s)

    def store_segments_batch(
        self,
        meeting_id: int,
        segments: list[dict],
        session: Optional[Session] = None,
    ) -> list[ConversationSegment]:
        """
        Store multiple conversation segments in a single transaction.

        Args:
            meeting_id: The meeting these segments belong to.
            segments: List of dicts with keys: speaker, start, end, text,
                      and optionally embedding.
            session: An existing session to reuse.

        Returns:
            List of created ConversationSegment objects.
        """
        def _store(s: Session) -> list[ConversationSegment]:
            db_segments: list[ConversationSegment] = []
            for seg in segments:
                db_seg = ConversationSegment(
                    meeting_id=meeting_id,
                    speaker=seg.get("speaker", "unknown"),
                    timestamp_start=seg["start"],
                    timestamp_end=seg["end"],
                    text=seg["text"],
                    embedding=seg.get("embedding"),
                )
                s.add(db_seg)
                db_segments.append(db_seg)
            s.flush()
            logger.info("Stored %d segments for meeting %d.", len(db_segments), meeting_id)
            return db_segments

        if session is not None:
            return _store(session)

        with self.get_session() as s:
            return _store(s)

    # ─────────────────────────────────────────────────────────────
    # Task helpers
    # ─────────────────────────────────────────────────────────────

    def store_task(
        self,
        title: str,
        meeting_id: int,
        assigned_by: Optional[str] = None,
        assigned_to: Optional[str] = None,
        deadline: Optional[str] = None,
        confidence: float = 0.0,
        user_id: Optional[int] = None,
        session: Optional[Session] = None,
    ) -> Task:
        """
        Store a task and automatically link it to a Person record.

        If ``assigned_to`` is a non-unknown name, this method resolves
        it to a Person record (creating one if missing) and sets the
        ``assigned_to_id`` foreign key.

        Args:
            title: Task description.
            meeting_id: The meeting this task was extracted from.
            assigned_by: Name of the person who assigned the task.
            assigned_to: Name of the person the task is assigned to.
            deadline: Deadline string (if detected).
            confidence: Extraction confidence (0.0–1.0).
            user_id: Owner user ID for multi-tenant isolation.
            session: An existing session to reuse.

        Returns:
            The created Task ORM object.
        """
        def _store(s: Session) -> Task:
            # Resolve assignee to Person record
            assigned_to_id: Optional[int] = None
            if assigned_to and assigned_to.lower() != "unknown":
                person = self.create_person_if_missing(assigned_to, user_id=user_id, session=s)
                assigned_to_id = person.id

            # Also ensure the assigner exists as a Person record
            if assigned_by and assigned_by.lower() != "unknown":
                self.create_person_if_missing(assigned_by, user_id=user_id, session=s)

            task = Task(
                title=title,
                assigned_by=assigned_by,
                assigned_to=assigned_to,
                assigned_to_id=assigned_to_id,
                deadline=deadline,
                meeting_id=meeting_id,
                status="pending",
                user_id=user_id,
            )
            s.add(task)
            s.flush()
            logger.info(
                "Stored task: id=%d, '%s' → %s (person_id=%s, meeting=%d)",
                task.id, title[:50], assigned_to, assigned_to_id, meeting_id,
            )
            return task

        if session is not None:
            return _store(session)

        with self.get_session() as s:
            return _store(s)

    # ─────────────────────────────────────────────────────────────
    # Pipeline-level persistence (single transaction)
    # ─────────────────────────────────────────────────────────────

    def persist_meeting_results(
        self,
        audio_path: str,
        title: Optional[str],
        participants: list[str],
        summary: str,
        segment_dicts: list[dict],
        extracted_tasks: list,
        meeting_id: Optional[int] = None,
        topics: Optional[list[str]] = None,
        user_id: Optional[int] = None,
    ) -> dict:
        """
        Persist all meeting processing results in a single transaction.

        This is the recommended method for the pipeline — it wraps
        everything in one session so either all writes succeed or
        all are rolled back.

        Args:
            audio_path: Path to the audio file.
            title: Meeting title.
            participants: List of participant names.
            summary: Generated summary text.
            segment_dicts: Transcript segments as dicts.
            extracted_tasks: List of ExtractedTask objects.
            meeting_id: Existing meeting id or None.
            topics: Optional list of topics.
            user_id: Owner user ID for multi-tenant isolation.

        Returns:
            Dict with ``meeting_id``, ``segments_stored``, ``tasks_stored``,
            ``people_stored`` counts.
        """
        import json

        with self.get_session() as session:
            # If user_id wasn't explicitly passed, try to inherit it from the existing meeting
            if user_id is None and meeting_id is not None:
                existing_meeting = session.query(Meeting).filter(Meeting.id == meeting_id).first()
                if existing_meeting and existing_meeting.user_id:
                    user_id = existing_meeting.user_id

            # ── 1. People — ensure all participants exist ─────────
            people_names: set[str] = set()
            for name in participants:
                if name and name.lower() != "unknown":
                    people_names.add(name)
            for task in extracted_tasks:
                if hasattr(task, "assigned_to") and task.assigned_to and task.assigned_to.lower() != "unknown":
                    people_names.add(task.assigned_to)
                if hasattr(task, "assigned_by") and task.assigned_by and task.assigned_by.lower() != "unknown":
                    people_names.add(task.assigned_by)

            for name in sorted(people_names):
                self.create_person_if_missing(name, user_id=user_id, session=session)

            logger.info("Ensured %d people exist: %s", len(people_names), sorted(people_names))

            # ── 2. Meeting — create or update ─────────────────────
            participants_json = json.dumps(sorted(participants)) if participants else None
            topics_json = json.dumps(topics) if topics else None
            meeting = self.store_meeting(
                title=title,
                audio_path=audio_path,
                participants=participants_json,
                summary=summary,
                topics=topics_json,
                status="completed",
                meeting_id=meeting_id,
                user_id=user_id,
                session=session,
            )
            mid = meeting.id

            # ── 3. Conversation segments ──────────────────────────
            stored_segments = self.store_segments_batch(mid, segment_dicts, session=session)

            # ── 4. Tasks — with person ID linking ─────────────────
            stored_tasks: list[Task] = []
            for task in extracted_tasks:
                t = self.store_task(
                    title=task.task,
                    meeting_id=mid,
                    assigned_by=task.assigned_by,
                    assigned_to=task.assigned_to,
                    deadline=getattr(task, "deadline", None),
                    confidence=getattr(task, "confidence", 0.0),
                    user_id=user_id,
                    session=session,
                )
                stored_tasks.append(t)

            logger.info(
                "Meeting %d persisted: %d segments, %d tasks, %d people.",
                mid, len(stored_segments), len(stored_tasks), len(people_names),
            )

        return {
            "meeting_id": mid,
            "segments_stored": len(stored_segments),
            "tasks_stored": len(stored_tasks),
            "people_stored": len(people_names),
        }

    # ─────────────────────────────────────────────────────────────
    # Query helpers (with optional user_id filtering)
    # ─────────────────────────────────────────────────────────────

    def get_meeting(self, meeting_id: int) -> Optional[Meeting]:
        """Retrieve a meeting by ID."""
        with self.get_session() as session:
            return session.query(Meeting).filter(Meeting.id == meeting_id).first()

    def list_meetings(self, limit: int = 50, user_id: Optional[int] = None) -> list[Meeting]:
        """List recent meetings, optionally filtered by user."""
        with self.get_session() as session:
            query = session.query(Meeting)
            if user_id is not None:
                query = query.filter(Meeting.user_id == user_id)
            return query.order_by(Meeting.date.desc()).limit(limit).all()

    def get_person_by_name(self, name: str, user_id: Optional[int] = None) -> Optional[Person]:
        """Find a person by name (case-insensitive)."""
        with self.get_session() as session:
            query = session.query(Person).filter(Person.name.ilike(name.strip()))
            if user_id is not None:
                query = query.filter(Person.user_id == user_id)
            return query.first()

    def list_people(self, limit: int = 100, user_id: Optional[int] = None) -> list[Person]:
        """List all known people, optionally filtered by user."""
        with self.get_session() as session:
            query = session.query(Person)
            if user_id is not None:
                query = query.filter(Person.user_id == user_id)
            return query.order_by(Person.name).limit(limit).all()

    def list_tasks(self, status: Optional[str] = None, limit: int = 100, user_id: Optional[int] = None, meeting_id: Optional[int] = None) -> list[Task]:
        """List tasks, optionally filtered by status, user, and meeting."""
        with self.get_session() as session:
            query = session.query(Task)
            if user_id is not None:
                query = query.filter(Task.user_id == user_id)
            if meeting_id is not None:
                query = query.filter(Task.meeting_id == meeting_id)
            if status:
                query = query.filter(Task.status == status)
            return query.order_by(Task.created_at.desc()).limit(limit).all()

    def search_segments(self, query: str, limit: int = 20) -> list[ConversationSegment]:
        """Full-text search across conversation segments (basic LIKE query)."""
        with self.get_session() as session:
            return (
                session.query(ConversationSegment)
                .filter(ConversationSegment.text.ilike(f"%{query}%"))
                .order_by(ConversationSegment.id.desc())
                .limit(limit)
                .all()
            )

    # ─────────────────────────────────────────────────────────────
    # Legacy aliases (kept for backward compatibility)
    # ─────────────────────────────────────────────────────────────

    def create_meeting(self, title: Optional[str] = None, participants: Optional[str] = None, user_id: Optional[int] = None) -> Meeting:
        """Create a new meeting record. Prefer ``store_meeting()``."""
        return self.store_meeting(title=title, participants=participants, user_id=user_id)

    def create_person(self, name: str, email: Optional[str] = None, user_id: Optional[int] = None) -> Person:
        """Create a new person. Prefer ``create_person_if_missing()``."""
        return self.create_person_if_missing(name=name, email=email, user_id=user_id)

    def get_or_create_person(self, name: str, email: Optional[str] = None, user_id: Optional[int] = None) -> Person:
        """Legacy alias for ``create_person_if_missing()``."""
        return self.create_person_if_missing(name=name, email=email, user_id=user_id)

    def create_task(
        self,
        title: str,
        assigned_by: Optional[str] = None,
        assigned_to: Optional[str] = None,
        deadline: Optional[str] = None,
        meeting_id: Optional[int] = None,
        user_id: Optional[int] = None,
    ) -> Task:
        """Create a task. Prefer ``store_task()``."""
        return self.store_task(
            title=title,
            meeting_id=meeting_id or 0,
            assigned_by=assigned_by,
            assigned_to=assigned_to,
            deadline=deadline,
            user_id=user_id,
        )

    def add_segments(self, meeting_id: int, segments: list[dict]) -> list[ConversationSegment]:
        """Add segments. Prefer ``store_segments_batch()``."""
        return self.store_segments_batch(meeting_id=meeting_id, segments=segments)

    def update_meeting(self, meeting_id: int, **kwargs) -> Optional[Meeting]:
        """Update meeting fields. Prefer ``store_meeting()``."""
        with self.get_session() as session:
            meeting = session.query(Meeting).filter(Meeting.id == meeting_id).first()
            if meeting:
                for key, value in kwargs.items():
                    if hasattr(meeting, key):
                        setattr(meeting, key, value)
                logger.info("Updated meeting: id=%d", meeting_id)
            return meeting
