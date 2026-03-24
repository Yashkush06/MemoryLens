"""
MemoryLens Meeting Processor.

Orchestrates the full end-to-end meeting processing pipeline:

    1. Validate and load the recorded audio file
    2. Transcribe audio via Faster-Whisper
    3. Produce timestamped transcript segments
    4. Map speakers using active speaker events (preferred) OR diarization fallback
    5. Extract structured tasks from the transcript
    6. Generate a meeting summary
    7. Store Meeting, ConversationSegments, Tasks, and People in the database

Every stage emits structured log messages so the pipeline is fully debuggable.

Usage (standalone):
    from memorylens.memory_engine.meeting_processor import process_meeting
    result = process_meeting("recordings/meeting_20260305_140000.wav")
"""

import time
from pathlib import Path
from typing import Optional

from memorylens.config.settings import settings
from memorylens.database.db_manager import DatabaseManager
from memorylens.memory_engine.summary_generator import SummaryGenerator
from memorylens.memory_engine.task_extractor import ExtractedTask, TaskExtractor
from memorylens.memory_engine.topic_detector import TopicDetector
from memorylens.memory_engine.pipeline_optimizer import PipelineOptimizer
from memorylens.shared.logging import get_logger
from memorylens.speaker_mapping.engine import SpeakerMappingEngine
from memorylens.transcription.transcript_processor import TranscriptProcessor
from memorylens.transcription.whisper_engine import TranscriptSegment, WhisperEngine

logger = get_logger("memory_engine.meeting_processor")


# ─────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────────
# MeetingProcessor class
# ─────────────────────────────────────────────────────────────────

class MeetingProcessor:
    """
    Full meeting processing pipeline.

    Orchestrates transcription, speaker mapping (active-speaker events +
    diarization fallback + anchoring), task extraction, summary generation,
    and database storage.
    """

    def __init__(
        self,
        db_manager: DatabaseManager,
        whisper_engine: Optional[WhisperEngine] = None,
        task_extractor: Optional[TaskExtractor] = None,
        summary_generator: Optional[SummaryGenerator] = None,
        transcript_processor: Optional[TranscriptProcessor] = None,
        speaker_engine: Optional[SpeakerMappingEngine] = None,
    ) -> None:
        """
        Initialize the meeting processor with all sub-engine dependencies.

        If no whisper_engine is provided, automatically selects
        ChunkedWhisperEngine (parallel) or WhisperEngine (single-pass)
        based on the ``MEMORYLENS_WHISPER_USE_CHUNKED`` setting.

        Args:
            db_manager: Database manager for persistence.
            whisper_engine: Transcription engine (auto-configured if None).
            task_extractor: Task extractor (rule-based or LLM).
            summary_generator: Summary generator.
            transcript_processor: Transcript segment processor.
            speaker_engine: Unified speaker mapping engine.
        """
        self.db = db_manager

        # Auto-select transcription engine
        if whisper_engine is not None:
            self.whisper = whisper_engine
        elif settings.whisper_use_chunked:
            from memorylens.transcription.chunked_transcriber import ChunkedWhisperEngine
            self.whisper = ChunkedWhisperEngine(
                chunk_duration=settings.whisper_chunk_duration,
                max_workers=settings.whisper_max_workers or None,
            )
            logger.info(
                "Using ChunkedWhisperEngine (chunk=%ds, workers=%s).",
                settings.whisper_chunk_duration,
                settings.whisper_max_workers or "auto",
            )
        else:
            self.whisper = WhisperEngine()

        self.task_extractor = task_extractor or TaskExtractor()
        self.summary_generator = summary_generator or SummaryGenerator()
        self.transcript_processor = transcript_processor or TranscriptProcessor()
        self.speaker_engine = speaker_engine or SpeakerMappingEngine()
        self.optimizer = PipelineOptimizer()
        logger.info("MeetingProcessor initialized with all sub-engines + optimizer.")

    # ─── Public API ───────────────────────────────────────────────

    def process_meeting(
        self,
        audio_path: str | Path,
        meeting_id: Optional[int] = None,
        speaker_events: Optional[list[dict]] = None,
        title: Optional[str] = None,
    ) -> dict:
        """
        Run the full end-to-end meeting processing pipeline.

        Pipeline stages:
            1. Validate audio file
            2. Transcribe with Faster-Whisper
            3. Map speakers (active events → diarization fallback → anchoring)
            4. Merge transcript segments
            5. Extract tasks
            6. Generate meeting summary
            7. Store everything in the database

        Args:
            audio_path: Path to the recorded audio file (.wav).
            meeting_id: Existing meeting DB id. If None, a new meeting is created.
            speaker_events: Optional active-speaker events from the browser extension.
                            Each dict has keys ``speaker`` (str) and ``timestamp`` (float).
            title: Optional meeting title.

        Returns:
            Dictionary with all processing results::

                {
                    "meeting_id": int,
                    "segments_count": int,
                    "tasks_count": int,
                    "participants": list[str],
                    "tasks": list[dict],
                    "summary": str,
                    "transcript": str,
                    "timings": dict[str, str],
                }

        Raises:
            FileNotFoundError: If the audio file does not exist.
            RuntimeError: If transcription produces zero segments.
        """
        from memorylens.shared.logging import PipelineLogger

        audio_path = Path(audio_path)
        pl = PipelineLogger("meeting_processing", logger)
        pl.pipeline_started(audio_file=audio_path.name)

        # ── Stage 1: Validate audio file ──────────────────────────
        pl.stage_start("Audio validation")

        if not audio_path.exists():
            pl.stage_error("Audio file not found: %s", audio_path)
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        file_size_mb = audio_path.stat().st_size / (1024 * 1024)
        pl.stage_complete("Audio validation", file=audio_path.name, size_mb=f"{file_size_mb:.2f}")

        # ── Stage 2: Transcribe audio ─────────────────────────────
        pl.stage_start("Transcription")

        raw_segments: list[TranscriptSegment] = self.whisper.transcribe(audio_path)

        if not raw_segments:
            pl.stage_error("Transcription returned zero segments.")
            raise RuntimeError("Transcription produced no segments — the audio may be silent or corrupt.")

        pl.stage_complete(
            "Transcription",
            segments=len(raw_segments),
            duration=f"{raw_segments[-1].end:.1f}s",
        )

        # ── Stage 3: Map speakers ─────────────────────────────────
        pl.stage_start("Speaker mapping")

        # Feed events into the engine and run the full mapping pipeline
        if speaker_events:
            self.speaker_engine.load_events(speaker_events)

        mapped_segments = self.speaker_engine.map_speakers(
            raw_segments, audio_path=str(audio_path),
        )

        speaker_set = sorted(set(s.speaker for s in mapped_segments))
        pl.stage_complete(
            "Speaker mapping",
            unique_speakers=len(speaker_set),
            names=speaker_set,
        )

        # ── Stage 4: Merge and finalise segments ──────────────────
        pl.stage_start("Segment merging")

        merged_segments = self.transcript_processor.merge_short_segments(mapped_segments)
        segment_dicts = self.transcript_processor.to_dicts(merged_segments)

        pl.stage_complete(
            "Segment merging",
            before=len(mapped_segments),
            after=len(merged_segments),
        )

        # ── Stage 5: Extract tasks ────────────────────────────────
        pl.stage_start("Task extraction")

        extracted_tasks: list[ExtractedTask] = self.task_extractor.extract_from_transcript(
            segment_dicts
        )

        for i, task in enumerate(extracted_tasks, 1):
            pl.stage_info(
                "  Task %d: \"%s\" (by: %s → to: %s, deadline: %s)",
                i, task.task, task.assigned_by, task.assigned_to, task.deadline,
            )

        pl.stage_complete("Task extraction", tasks_found=len(extracted_tasks))

        # ── Stage 6: Generate summary ─────────────────────────────
        pl.stage_start("Summary generation")

        participants = sorted(set(
            seg.get("speaker", "unknown")
            for seg in segment_dicts
            if seg.get("speaker", "unknown") != "unknown"
        ))

        summary = self.summary_generator.generate(
            segments=segment_dicts,
            tasks=extracted_tasks,
            participants=participants,
            title=title,
        )

        pl.stage_complete("Summary generation", length=f"{len(summary)} chars")

        # ── Stage 7: Detect topics ────────────────────────────────
        pl.stage_start("Topic detection")

        topic_detector = TopicDetector()
        topics = topic_detector.detect(segment_dicts)

        pl.stage_complete("Topic detection", topics=len(topics))

        # ── Stage 8: Store in database ────────────────────────────
        pl.stage_start("Database write")

        meeting_id = self._store_results(
            meeting_id=meeting_id,
            audio_path=str(audio_path),
            title=title,
            participants=participants,
            summary=summary,
            topics=topics,
            segment_dicts=segment_dicts,
            extracted_tasks=extracted_tasks,
        )

        pl.stage_complete(
            "Database write",
            meeting_id=meeting_id,
            segments=len(segment_dicts),
            tasks=len(extracted_tasks),
            people=len(participants),
        )

        # ── Pipeline complete ─────────────────────────────────────
        timings = pl.pipeline_complete()

        formatted_transcript = self.transcript_processor.format_transcript(merged_segments)
        logger.info("=" * 60)

        return {
            "meeting_id": meeting_id,
            "segments_count": len(segment_dicts),
            "tasks_count": len(extracted_tasks),
            "participants": participants,
            "tasks": [t.to_dict() for t in extracted_tasks],
            "summary": summary,
            "topics": topics,
            "transcript": formatted_transcript,
            "timings": timings,
        }

    # NOTE: Speaker mapping is now handled by SpeakerMappingEngine
    # (see memorylens/speaker_mapping/engine.py)

    # ─── Database storage (private) ───────────────────────────────

    def _store_results(
        self,
        meeting_id: Optional[int],
        audio_path: str,
        title: Optional[str],
        participants: list[str],
        summary: str,
        topics: list[str],
        segment_dicts: list[dict],
        extracted_tasks: list[ExtractedTask],
    ) -> int:
        """
        Persist all pipeline results into the database in a single transaction.

        Creates or updates:
        - People (deduplicated, case-insensitive)
        - Meeting record
        - ConversationSegment records (linked to meeting)
        - Task records (linked to meeting and resolved to Person IDs)

        Args:
            meeting_id: Existing meeting id or None to create a new one.
            audio_path: Path to the audio file.
            title: Meeting title.
            participants: List of unique speaker names.
            summary: Generated meeting summary.
            segment_dicts: Transcript segments as dicts.
            extracted_tasks: Extracted tasks.

        Returns:
            The meeting ID (existing or newly created).
        """
        result = self.db.persist_meeting_results(
            audio_path=audio_path,
            title=title,
            participants=participants,
            summary=summary,
            topics=topics,
            segment_dicts=segment_dicts,
            extracted_tasks=extracted_tasks,
            meeting_id=meeting_id,
        )

        return result["meeting_id"]


# ─────────────────────────────────────────────────────────────────
# Standalone convenience function
# ─────────────────────────────────────────────────────────────────

def process_meeting(
    audio_file_path: str,
    title: Optional[str] = None,
    speaker_events: Optional[list[dict]] = None,
) -> dict:
    """
    Process a meeting from an audio file — standalone entry point.

    This bootstraps all required services (database, transcription, etc.)
    and runs the full pipeline. Use this when calling the processor
    directly from a script or the CLI rather than through the API.

    Args:
        audio_file_path: Path to the recorded meeting audio file.
        title: Optional meeting title.
        speaker_events: Optional list of speaker events from the extension.
                        Each dict must have ``speaker`` (str) and ``timestamp`` (float).

    Returns:
        Dictionary with processing results (see ``MeetingProcessor.process_meeting``).

    Example::

        from memorylens.memory_engine.meeting_processor import process_meeting

        result = process_meeting("recordings/meeting_20260305_140000.wav")
        print(f"Meeting {result['meeting_id']}: {result['tasks_count']} tasks found")
        print(result["summary"])
    """
    logger.info("process_meeting() called for: %s", audio_file_path)

    # Bootstrap database
    db_manager = DatabaseManager()
    db_manager.init_db()

    # Create processor with defaults
    processor = MeetingProcessor(db_manager=db_manager)

    # Run pipeline
    return processor.process_meeting(
        audio_path=audio_file_path,
        speaker_events=speaker_events,
        title=title,
    )
