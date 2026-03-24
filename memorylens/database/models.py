"""
MemoryLens Database Models.

SQLAlchemy ORM models for the MemoryLens database.
Includes User model for multi-tenant SaaS support.
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    """Base class for all MemoryLens models."""
    pass


class User(Base):
    """Represents a registered MemoryLens user (SaaS account)."""

    __tablename__ = "users"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    name: str = Column(String(255), nullable=False)
    email: str = Column(String(255), nullable=False, unique=True, index=True)
    hashed_password: str = Column(String(255), nullable=False)
    created_at: datetime = Column(DateTime, default=datetime.utcnow)

    # Relationships
    meetings = relationship("Meeting", back_populates="user", cascade="all, delete-orphan")
    people = relationship("Person", back_populates="user", cascade="all, delete-orphan")
    tasks = relationship("Task", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<User(id={self.id}, email='{self.email}')>"


class Person(Base):
    """Represents a person known to MemoryLens (contact/participant)."""

    __tablename__ = "people"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    user_id: int = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    name: str = Column(String(255), nullable=False, index=True)
    email: str | None = Column(String(255), nullable=True)
    created_at: datetime = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="people")
    voice_profile = relationship("VoiceProfile", back_populates="person", uselist=False)
    assigned_tasks = relationship(
        "Task", foreign_keys="Task.assigned_to_id", back_populates="assigned_to_person"
    )

    def __repr__(self) -> str:
        return f"<Person(id={self.id}, name='{self.name}')>"


class Meeting(Base):
    """Represents a recorded meeting."""

    __tablename__ = "meetings"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    user_id: int = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    title: str | None = Column(String(500), nullable=True)
    date: datetime = Column(DateTime, default=datetime.utcnow, index=True)
    participants: str | None = Column(Text, nullable=True)  # JSON-encoded list
    summary: str | None = Column(Text, nullable=True)
    topics: str | None = Column(Text, nullable=True)  # JSON-encoded list of topic strings
    audio_path: str | None = Column(String(1000), nullable=True)
    status: str = Column(String(50), default="recording")  # recording | processing | completed

    # Relationships
    user = relationship("User", back_populates="meetings")
    segments = relationship("ConversationSegment", back_populates="meeting", cascade="all, delete-orphan")
    tasks = relationship("Task", back_populates="meeting", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Meeting(id={self.id}, title='{self.title}', date={self.date})>"


class ConversationSegment(Base):
    """Represents a single segment of conversation within a meeting."""

    __tablename__ = "conversation_segments"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    meeting_id: int = Column(Integer, ForeignKey("meetings.id"), nullable=False, index=True)
    speaker: str = Column(String(255), default="unknown")
    timestamp_start: float = Column(Float, nullable=False)
    timestamp_end: float = Column(Float, nullable=False)
    text: str = Column(Text, nullable=False)
    embedding: str | None = Column(Text, nullable=True)  # JSON-encoded vector

    # Relationships
    meeting = relationship("Meeting", back_populates="segments")

    def __repr__(self) -> str:
        return f"<ConversationSegment(id={self.id}, speaker='{self.speaker}', start={self.timestamp_start})>"


class Task(Base):
    """Represents a task extracted from a meeting."""

    __tablename__ = "tasks"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    user_id: int = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    title: str = Column(String(500), nullable=False)
    assigned_by: str | None = Column(String(255), nullable=True)
    assigned_to: str | None = Column(String(255), nullable=True)
    assigned_to_id: int | None = Column(Integer, ForeignKey("people.id"), nullable=True)
    deadline: str | None = Column(String(255), nullable=True)
    status: str = Column(String(50), default="pending")  # pending | in_progress | completed
    meeting_id: int | None = Column(Integer, ForeignKey("meetings.id"), nullable=True, index=True)
    created_at: datetime = Column(DateTime, default=datetime.utcnow)

    # Relationships
    user = relationship("User", back_populates="tasks")
    meeting = relationship("Meeting", back_populates="tasks")
    assigned_to_person = relationship("Person", foreign_keys=[assigned_to_id], back_populates="assigned_tasks")

    def __repr__(self) -> str:
        return f"<Task(id={self.id}, title='{self.title}', status='{self.status}')>"


class VoiceProfile(Base):
    """Stores a voice embedding for speaker identification."""

    __tablename__ = "voice_profiles"

    id: int = Column(Integer, primary_key=True, autoincrement=True)
    person_id: int = Column(Integer, ForeignKey("people.id"), nullable=False, unique=True)
    embedding: str | None = Column(Text, nullable=True)  # JSON-encoded embedding vector
    sample_count: int = Column(Integer, default=0)

    # Relationships
    person = relationship("Person", back_populates="voice_profile")

    def __repr__(self) -> str:
        return f"<VoiceProfile(person_id={self.person_id}, samples={self.sample_count})>"
