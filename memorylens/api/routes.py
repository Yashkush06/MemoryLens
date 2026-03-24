"""
MemoryLens API Routes.

FastAPI endpoints for authentication, meeting management, task tracking,
people, search, and browser extension communication.
"""

import json
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from memorylens.api.auth import (
    LoginRequest,
    RegisterRequest,
    TokenData,
    TokenResponse,
    UserResponse,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from memorylens.audio.audio_manager import AudioManager
from memorylens.database.db_manager import DatabaseManager
from memorylens.database.models import Meeting, User, Task, Person, ConversationSegment, VoiceProfile
from memorylens.extension_api.event_handler import EventHandler
from memorylens.extension_api.events import GenericExtensionEvent
from memorylens.memory_engine.meeting_processor import MeetingProcessor
from memorylens.search.query_engine import QueryEngine
from memorylens.shared.logging import get_logger

logger = get_logger("api.routes")

router = APIRouter()

# ─── Singleton dependencies ──────────────────────────────────────
# These are created once and reused across requests.

_audio_manager: Optional[AudioManager] = None
_event_handler: Optional[EventHandler] = None
_query_engine: Optional[QueryEngine] = None
_meeting_processor: Optional[MeetingProcessor] = None


def _get_db(request: Request) -> DatabaseManager:
    """Get database manager from app state."""
    return request.app.state.db_manager


def _get_audio_manager() -> AudioManager:
    global _audio_manager
    if _audio_manager is None:
        _audio_manager = AudioManager()
    return _audio_manager


def _get_event_handler(request: Optional[Request] = None) -> EventHandler:
    global _event_handler
    if _event_handler is None:
        audio_mgr = _get_audio_manager()
        _event_handler = EventHandler(audio_manager=audio_mgr)
    # Inject DB and processor if available (from request context)
    if request is not None:
        db = _get_db(request)
        _event_handler.set_db_manager(db)
        if _event_handler._meeting_processor is None:
            processor = _get_meeting_processor(db)
            _event_handler.set_meeting_processor(processor)
    return _event_handler


def _get_query_engine(db: DatabaseManager) -> QueryEngine:
    global _query_engine
    if _query_engine is None:
        _query_engine = QueryEngine(db_manager=db)
    return _query_engine


def _get_meeting_processor(db: DatabaseManager) -> MeetingProcessor:
    global _meeting_processor
    if _meeting_processor is None:
        _meeting_processor = MeetingProcessor(db_manager=db)
    return _meeting_processor


# ─── Request / Response Models ───────────────────────────────────

class MeetingStartRequest(BaseModel):
    title: Optional[str] = Field(None, description="Optional meeting title.")


class MeetingStartResponse(BaseModel):
    meeting_id: int
    status: str
    audio_path: str


class MeetingEndResponse(BaseModel):
    meeting_id: int
    status: str
    audio_path: Optional[str] = None
    processing: bool = False


class SearchRequest(BaseModel):
    query: str = Field(..., description="Search query text.")
    mode: str = Field("hybrid", description="Search mode: 'text', 'semantic', or 'hybrid'.")
    limit: int = Field(10, description="Max results to return.", ge=1, le=100)


class TaskResponse(BaseModel):
    id: int
    title: str
    assigned_by: Optional[str] = None
    assigned_to: Optional[str] = None
    deadline: Optional[str] = None
    status: str
    meeting_id: Optional[int] = None


class PersonResponse(BaseModel):
    id: int
    name: str
    email: Optional[str] = None


class MeetingResponse(BaseModel):
    id: int
    title: Optional[str] = None
    date: str
    participants: Optional[list[str]] = None
    summary: Optional[str] = None
    status: str


# ─── System / Models ─────────────────────────────────────────────
@router.get("/system/models/status", tags=["System"])
async def get_models_status():
    """Get status of locally stored AI models."""
    from memorylens.shared.model_manager import ModelManager
    return ModelManager.get_status()

@router.post("/system/models/download", tags=["System"])
async def download_models():
    """Trigger background download of required AI models."""
    from memorylens.shared.model_manager import ModelManager
    ModelManager.download_whisper_model()
    return {"status": "started"}

# ─── Health Check ────────────────────────────────────────────────

@router.get("/", tags=["Health"])
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "service": "MemoryLens", "version": "0.1.0"}


# ─── Authentication ─────────────────────────────────────────────

@router.post("/auth/register", response_model=TokenResponse, tags=["Auth"])
async def register(request: Request, body: RegisterRequest):
    """
    Register a new user account.

    Returns a JWT access token on success.
    """
    db = _get_db(request)

    # Check if user already exists
    existing = db.get_user_by_email(body.email)
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    # Validate
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")
    if not body.name.strip():
        raise HTTPException(status_code=400, detail="Name is required.")

    # Create user
    hashed = hash_password(body.password)
    user = db.create_user(name=body.name.strip(), email=body.email, hashed_password=hashed)

    # Generate token
    token = create_access_token(user_id=user.id, email=user.email)

    logger.info("New user registered: id=%d, email='%s'", user.id, user.email)
    return TokenResponse(
        access_token=token,
        user={
            "id": user.id,
            "name": user.name,
            "email": user.email,
        },
    )


@router.post("/auth/login", response_model=TokenResponse, tags=["Auth"])
async def login(request: Request, body: LoginRequest):
    """
    Authenticate and receive a JWT access token.
    """
    db = _get_db(request)

    user = db.get_user_by_email(body.email)
    if not user or not verify_password(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_access_token(user_id=user.id, email=user.email)

    logger.info("User logged in: id=%d, email='%s'", user.id, user.email)
    return TokenResponse(
        access_token=token,
        user={
            "id": user.id,
            "name": user.name,
            "email": user.email,
        },
    )


@router.get("/auth/me", response_model=UserResponse, tags=["Auth"])
async def get_me(request: Request, current_user: TokenData = Depends(get_current_user)):
    """
    Get the currently authenticated user's profile.
    """
    db = _get_db(request)
    user = db.get_user_by_id(current_user.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    return UserResponse(
        id=user.id,
        name=user.name,
        email=user.email,
        created_at=user.created_at.isoformat() if user.created_at else "",
    )


# ─── Meeting Endpoints ──────────────────────────────────────────

@router.post("/meeting/start", response_model=MeetingStartResponse, tags=["Meetings"])
async def start_meeting(
    request: Request,
    body: MeetingStartRequest = MeetingStartRequest(),
    current_user: TokenData = Depends(get_current_user),
):
    """
    Start recording a new meeting.

    Creates a meeting record and begins audio recording.
    """
    db = _get_db(request)
    audio_mgr = _get_audio_manager()

    if audio_mgr.is_recording:
        raise HTTPException(status_code=409, detail="A recording is already in progress.")

    # Create meeting in DB
    meeting = db.create_meeting(title=body.title, user_id=current_user.user_id)

    # Start recording
    try:
        audio_path = audio_mgr.start_meeting_recording()
    except Exception as e:
        logger.error("Failed to start recording: %s", e)
        raise HTTPException(status_code=500, detail=f"Failed to start recording: {e}")

    logger.info("Meeting started: id=%d, user=%d", meeting.id, current_user.user_id)
    return MeetingStartResponse(
        meeting_id=meeting.id,
        status="recording",
        audio_path=str(audio_path),
    )


@router.post("/meeting/end", response_model=MeetingEndResponse, tags=["Meetings"])
async def end_meeting(
    request: Request,
    current_user: TokenData = Depends(get_current_user),
):
    """
    Stop the current meeting recording and trigger processing.

    Stops audio recording and initiates the processing pipeline
    (transcription, task extraction, summary generation).
    """
    db = _get_db(request)
    audio_mgr = _get_audio_manager()
    event_handler = _get_event_handler()

    if not audio_mgr.is_recording:
        raise HTTPException(status_code=400, detail="No recording in progress.")

    # Stop recording
    audio_path = audio_mgr.stop_meeting_recording()
    if not audio_path:
        raise HTTPException(status_code=500, detail="Failed to save recording.")

    # Get the latest meeting for this user
    meetings = db.list_meetings(limit=1, user_id=current_user.user_id)
    if not meetings:
        raise HTTPException(status_code=500, detail="No meeting record found.")

    meeting = meetings[0]

    # Collect speaker events before clearing
    speaker_events = event_handler.get_speaker_events()
    event_handler.clear()

    # Trigger processing (in a real app, this would be async/background)
    try:
        processor = _get_meeting_processor(db)
        processor.process_meeting(
            audio_path=audio_path,
            meeting_id=meeting.id,
            speaker_events=speaker_events,
            title=meeting.title,
        )
        processing_status = True
    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        logger.error("Meeting processing failed: %s", e)
        processing_status = False
        # Update meeting status to indicate failure
        db.update_meeting(meeting.id, status="failed")

        # Write a dedicated error log for the user to find (same folder as recordings)
        try:
            from memorylens.config.settings import settings

            recordings_dir = settings.recordings_path
            recordings_dir.mkdir(parents=True, exist_ok=True)
            error_log_path = recordings_dir / f"meeting_end_error_{meeting.id}.log"
            with open(error_log_path, "w", encoding="utf-8") as f:
                f.write("=" * 60 + "\n")
                f.write(f"ERROR LOG: Meeting {meeting.id}\n")
                f.write(f"Time: {datetime.now().isoformat()}\n")
                f.write(f"Meeting Title: {meeting.title}\n")
                f.write(f"Audio Path: {audio_path}\n")
                f.write("-" * 60 + "\n")
                f.write(f"Exception Type: {type(e).__name__}\n")
                f.write(f"Exception Message: {str(e)}\n\n")
                f.write("Traceback:\n")
                f.write(error_details)
                f.write("-" * 60 + "\n")
        except Exception as le:
            logger.error("Failed to write meeting end error log: %s", le)

    logger.info("Meeting ended: id=%d, processed=%s", meeting.id, processing_status)
    return MeetingEndResponse(
        meeting_id=meeting.id,
        status="completed" if processing_status else "failed",
        audio_path=str(audio_path),
        processing=processing_status,
    )


@router.get("/meetings", response_model=list[MeetingResponse], tags=["Meetings"])
async def list_meetings(
    request: Request,
    limit: int = 50,
    current_user: TokenData = Depends(get_current_user),
):
    """List recent meetings for the authenticated user."""
    db = _get_db(request)
    meetings = db.list_meetings(limit=limit, user_id=current_user.user_id)

    results = []
    for m in meetings:
        participants = None
        if m.participants:
            try:
                participants = json.loads(m.participants)
            except json.JSONDecodeError:
                participants = [m.participants]

        results.append(MeetingResponse(
            id=m.id,
            title=m.title,
            date=m.date.isoformat() if m.date else "",
            participants=participants,
            summary=m.summary,
            status=m.status,
        ))

    return results


@router.get("/meeting/{meeting_id}", tags=["Meetings"])
async def get_meeting_detail(
    request: Request,
    meeting_id: int,
    current_user: TokenData = Depends(get_current_user),
):
    """Get detailed info for a specific meeting."""
    db = _get_db(request)
    
    with db.get_session() as session:
        meeting = session.query(Meeting).filter(Meeting.id == meeting_id).first()
        if not meeting:
            raise HTTPException(status_code=404, detail="Meeting not found.")

        participants = None
        if meeting.participants:
            try:
                participants = json.loads(meeting.participants)
            except json.JSONDecodeError:
                participants = [meeting.participants]

        topics = None
        if meeting.topics:
            try:
                topics = json.loads(meeting.topics)
            except json.JSONDecodeError:
                topics = []

        import os
        audio_url = None
        if meeting.audio_path:
            audio_url = f"/recordings/{os.path.basename(meeting.audio_path)}"

        # Serialize tasks
        tasks = [
            {
                "id": t.id,
                "title": t.title,
                "assigned_by": t.assigned_by,
                "assigned_to": t.assigned_to,
                "deadline": t.deadline,
                "status": t.status,
            }
            for t in meeting.tasks
        ]

        return {
            "id": meeting.id,
            "title": meeting.title,
            "date": meeting.date.isoformat() if meeting.date else "",
            "participants": participants,
            "summary": meeting.summary,
            "topics": topics,
            "status": meeting.status,
            "audio_url": audio_url,
            "tasks": tasks,
        }


# ─── Meeting Upload ──────────────────────────────────────────────

@router.post("/upload_meeting", tags=["Meetings"])
async def upload_meeting(
    request: Request,
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    current_user: TokenData = Depends(get_current_user),
):
    """Upload an audio file and process it as a new meeting."""
    from memorylens.config.settings import settings
    from memorylens.database.models import Meeting

    db = _get_db(request)

    # 1. Save uploaded file
    recordings_dir = settings.recordings_path
    recordings_dir.mkdir(parents=True, exist_ok=True)
    dest = recordings_dir / file.filename
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    logger.info("Saved uploaded audio to %s", dest)

    # 2. Create a meeting record with status 'processing'
    meeting = db.store_meeting(
        title=title or file.filename,
        audio_path=str(dest),
        status="processing",
        user_id=current_user.user_id,
    )
    meeting_id = meeting.id

    # 3. Process in background thread
    processor = _get_meeting_processor(db)

    def _background_process():
        try:
            logger.info("Starting background processing for meeting %d", meeting_id)
            processor.process_meeting(
                audio_path=str(dest),
                meeting_id=meeting_id,
                title=title or file.filename,
            )
            logger.info("Upload processing complete for meeting %d", meeting_id)
        except Exception as e:
            import traceback
            error_details = traceback.format_exc()
            logger.error("Upload processing failed for meeting %d: %s", meeting_id, e)
            
            # Write a dedicated error log for the user to find
            try:
                error_log_path = recordings_dir / f"upload_error_{meeting_id}.log"
                with open(error_log_path, "w", encoding='utf-8') as f:
                    f.write("=" * 60 + "\n")
                    f.write(f"ERROR LOG: Meeting {meeting_id}\n")
                    f.write(f"Time: {datetime.now().isoformat()}\n")
                    f.write(f"Meeting Title: {title or file.filename}\n")
                    f.write(f"Audio Path: {dest}\n")
                    f.write("-" * 60 + "\n")
                    f.write(f"Exception Type: {type(e).__name__}\n")
                    f.write(f"Exception Message: {str(e)}\n\n")
                    f.write("Traceback:\n")
                    f.write(error_details)
                    f.write("-" * 60 + "\n")
            except Exception as le:
                logger.error("Failed to write error log: %s", le)

            try:
                db.update_meeting(meeting_id, status="failed")
            except Exception:
                pass

    thread = threading.Thread(target=_background_process, daemon=True)
    thread.start()

    return {"status": "processing", "meeting_id": meeting_id}


@router.get("/meeting/{meeting_id}/status", tags=["Meetings"])
async def get_meeting_status(
    request: Request,
    meeting_id: int,
    current_user: TokenData = Depends(get_current_user),
):
    """Poll the processing status of a meeting."""
    db = _get_db(request)
    meeting = db.get_meeting(meeting_id)
    if not meeting:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    return {"status": meeting.status, "meeting_id": meeting.id}


# ─── Extension Events ────────────────────────────────────────────

@router.post("/extension/event", tags=["Extension"])
async def handle_extension_event(request: Request, event: GenericExtensionEvent):
    """
    Receive an event from the browser extension.

    Handles: meeting_start, speaker_change, meeting_end.

    On meeting_end, automatically stops recording and triggers
    the full processing pipeline in a background thread.
    """
    handler = _get_event_handler(request)
    result = handler.handle_event(event)
    return result


@router.post("/speaker/event", tags=["Extension"])
async def handle_speaker_event(request: Request, event: GenericExtensionEvent):
    """
    Receive an event from the browser extension (legacy endpoint).

    Accepts speaker changes, meeting detection, and other events.
    """
    handler = _get_event_handler(request)
    result = handler.handle_event(event)
    return result


@router.get("/extension/status", tags=["Extension"])
async def extension_status(request: Request):
    """Get the current meeting/event handler state."""
    handler = _get_event_handler(request)
    return handler.get_status()


# ─── Tasks ───────────────────────────────────────────────────────

@router.get("/tasks", response_model=list[TaskResponse], tags=["Tasks"])
async def list_tasks(
    request: Request,
    status: Optional[str] = None,
    meeting_id: Optional[int] = None,
    limit: int = 100,
    current_user: TokenData = Depends(get_current_user),
):
    """List tasks for the authenticated user, optionally filtered by status and meeting."""
    db = _get_db(request)
    tasks = db.list_tasks(status=status, limit=limit, user_id=current_user.user_id, meeting_id=meeting_id)

    return [
        TaskResponse(
            id=t.id,
            title=t.title,
            assigned_by=t.assigned_by,
            assigned_to=t.assigned_to,
            deadline=t.deadline,
            status=t.status,
            meeting_id=t.meeting_id,
        )
        for t in tasks
    ]


@router.patch("/tasks/{task_id}", tags=["Tasks"])
async def update_task_status(
    request: Request,
    task_id: int,
    current_user: TokenData = Depends(get_current_user),
):
    """Toggle a task's status between pending and completed."""
    db = _get_db(request)
    with db.get_session() as session:
        task = session.query(Task).filter(Task.id == task_id).first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found.")
        task.status = "completed" if task.status == "pending" else "pending"
        session.flush()
        return {"id": task.id, "status": task.status}


# ─── People ──────────────────────────────────────────────────────

@router.get("/people", response_model=list[PersonResponse], tags=["People"])
async def list_people(
    request: Request,
    limit: int = 100,
    current_user: TokenData = Depends(get_current_user),
):
    """List all known people for the authenticated user."""
    db = _get_db(request)
    people = db.list_people(limit=limit, user_id=current_user.user_id)

    return [
        PersonResponse(
            id=p.id,
            name=p.name,
            email=p.email,
        )
        for p in people
    ]


@router.get("/people/{person_id}/insights", tags=["People"])
async def get_person_insights(
    request: Request,
    person_id: int,
    current_user: TokenData = Depends(get_current_user),
):
    """
    Get memory insights for a person.

    Returns:
        - meetings attended
        - tasks assigned / completed / pending
        - most discussed topics
        - speaking stats
    """
    from memorylens.memory_engine.person_insights import PersonInsights

    db = _get_db(request)
    try:
        insights = PersonInsights(db_manager=db)
        return insights.get_insights(person_id=person_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# ─── Conversation Replay ─────────────────────────────────────────

@router.get("/meeting/{meeting_id}/moment", tags=["Replay"])
async def get_moment(
    request: Request,
    meeting_id: int,
    timestamp: float,
    context: float = 5.0,
    current_user: TokenData = Depends(get_current_user),
):
    """
    Get the transcript segment and audio snippet at a specific moment.

    Args:
        meeting_id: Meeting ID to look up.
        timestamp: Target time in seconds from meeting start.
        context: Seconds of surrounding context to include.

    Returns:
        The matching segment, surrounding context, and audio snippet path.
    """
    from memorylens.memory_engine.conversation_replay import ConversationReplay

    db = _get_db(request)
    try:
        replay = ConversationReplay(db_manager=db)
        result = replay.get_moment(
            meeting_id=meeting_id,
            timestamp=timestamp,
            context_window=context,
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/meeting/{meeting_id}/transcript", tags=["Replay"])
async def get_transcript(
    request: Request,
    meeting_id: int,
    current_user: TokenData = Depends(get_current_user),
):
    """Return the full transcript for a meeting, ordered by timestamp."""
    from memorylens.memory_engine.conversation_replay import ConversationReplay

    db = _get_db(request)
    replay = ConversationReplay(db_manager=db)
    segments = replay.get_full_transcript(meeting_id)
    return {"meeting_id": meeting_id, "segments": segments, "count": len(segments)}



@router.post("/search", tags=["Search"])
async def search_conversations(
    request: Request,
    body: SearchRequest,
    current_user: TokenData = Depends(get_current_user),
):
    """
    Search past conversations using text and/or semantic search.

    Modes:
    - 'text': Database LIKE query.
    - 'semantic': Embedding-based similarity search.
    - 'hybrid': Both text and semantic search combined.
    """
    db = _get_db(request)
    engine = _get_query_engine(db)
    result = engine.query_memory(question=body.query, limit=body.limit)
    return result.to_dict()


@router.post("/query", tags=["Search"])
async def query_memory_endpoint(
    request: Request,
    body: SearchRequest,
    current_user: TokenData = Depends(get_current_user),
):
    """
    Query meeting memory with a natural-language question.

    Example questions:
    - "What did Rahul promise last week?"
    - "Show tasks assigned to Priya"
    - "Security audit discussions"

    Returns matching conversation segments, tasks, and a generated answer.
    """
    db = _get_db(request)
    engine = _get_query_engine(db)
    result = engine.query_memory(question=body.query, limit=body.limit)
    return result.to_dict()
