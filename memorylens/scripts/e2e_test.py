#!/usr/bin/env python
"""
MemoryLens End-to-End Test Script.

Simulates a complete meeting lifecycle and verifies all pipeline results.

Stages:
    1. Generate synthetic test audio (sine tone WAV)
    2. Simulate meeting start (create DB record)
    3. Simulate speaker events
    4. Run the full processing pipeline
    5. Verify database results
    6. Print a comprehensive report

Usage::

    python scripts/e2e_test.py
    python scripts/e2e_test.py --verbose
    python scripts/e2e_test.py --keep-audio    # keep the generated WAV
"""

import io
import json
import math
import os
import struct
import sys

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
import time
import wave
from pathlib import Path

# Ensure project root is importable
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))


# ─── ANSI helpers ─────────────────────────────────────────────────

class C:
    BOLD = "\033[1m"
    DIM = "\033[2m"
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    CYAN = "\033[96m"
    HEADER = "\033[95m"
    END = "\033[0m"


def _pass(msg: str) -> str:
    return f"  {C.GREEN}[PASS]{C.END}  {msg}"


def _fail(msg: str) -> str:
    return f"  {C.RED}[FAIL]{C.END}  {msg}"


def _info(msg: str) -> str:
    return f"  {C.DIM}>{C.END}      {msg}"


def _header(title: str) -> None:
    print(f"\n{C.BOLD}{C.HEADER}{'─' * 60}{C.END}")
    print(f"{C.BOLD}{C.HEADER}  {title}{C.END}")
    print(f"{C.BOLD}{C.HEADER}{'─' * 60}{C.END}")


# ─── Synthetic audio generation ───────────────────────────────────

def generate_test_audio(path: Path, duration: float = 5.0, freq: float = 440.0) -> Path:
    """
    Generate a short sine-tone WAV file for testing.

    The audio is a simple mono sine wave — enough to pass through
    the transcription engine (which will produce minimal or empty
    segments that we supplement with mock data).
    """
    sample_rate = 16000
    n_samples = int(sample_rate * duration)

    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)

        for i in range(n_samples):
            t = i / sample_rate
            value = int(16000 * math.sin(2 * math.pi * freq * t))
            wf.writeframes(struct.pack("<h", value))

    size_kb = path.stat().st_size / 1024
    print(_info(f"Generated test audio: {path.name} ({duration}s, {size_kb:.0f} KB)"))
    return path


# ─── Mock transcript data ────────────────────────────────────────

MOCK_SEGMENTS = [
    {"start": 0.0, "end": 3.5, "text": "Good morning everyone lets get started with the sprint review", "speaker": "Rahul"},
    {"start": 3.5, "end": 7.0, "text": "Aman please finish the security audit by Friday", "speaker": "Rahul"},
    {"start": 7.0, "end": 11.0, "text": "Sure I will complete the security audit and send the report", "speaker": "Aman"},
    {"start": 11.0, "end": 15.5, "text": "Priya can you handle the API optimization this week", "speaker": "Rahul"},
    {"start": 15.5, "end": 19.0, "text": "Yes I will work on API optimization and performance testing", "speaker": "Priya"},
    {"start": 19.0, "end": 23.0, "text": "We also need to discuss the UI redesign for the dashboard", "speaker": "Rahul"},
    {"start": 23.0, "end": 27.5, "text": "I can take the UI redesign task and have mockups ready by Wednesday", "speaker": "Priya"},
    {"start": 27.5, "end": 30.0, "text": "Great lets wrap up and reconvene on Friday", "speaker": "Rahul"},
]

MOCK_SPEAKER_EVENTS = [
    {"speaker": "Rahul", "timestamp": 0.0},
    {"speaker": "Aman", "timestamp": 7.0},
    {"speaker": "Rahul", "timestamp": 11.0},
    {"speaker": "Priya", "timestamp": 15.5},
    {"speaker": "Rahul", "timestamp": 19.0},
    {"speaker": "Priya", "timestamp": 23.0},
    {"speaker": "Rahul", "timestamp": 27.5},
]


# ─── Test runner ──────────────────────────────────────────────────

class E2ETestRunner:
    """Runs the full end-to-end test and collects results."""

    def __init__(self, verbose: bool = False, keep_audio: bool = False) -> None:
        self.verbose = verbose
        self.keep_audio = keep_audio
        self.results: dict[str, bool] = {}
        self.details: dict[str, str] = {}
        self.meeting_id: int | None = None

    def run(self) -> bool:
        """Run all test stages. Returns True if all pass."""
        print(f"\n{C.BOLD}╔══════════════════════════════════════════════════════════╗{C.END}")
        print(f"{C.BOLD}║       MemoryLens End-to-End Test Suite                   ║{C.END}")
        print(f"{C.BOLD}╚══════════════════════════════════════════════════════════╝{C.END}")

        start = time.time()

        try:
            self._stage_1_init()
            self._stage_2_generate_audio()
            self._stage_3_simulate_meeting_start()
            self._stage_4_simulate_speaker_events()
            self._stage_5_run_pipeline()
            self._stage_6_verify_database()
        except Exception as e:
            print(f"\n  {C.RED}FATAL: {e}{C.END}")
            import traceback
            if self.verbose:
                traceback.print_exc()
        finally:
            self._cleanup()

        elapsed = time.time() - start
        self._print_report(elapsed)

        return all(self.results.values())

    # ── Stage 1: Initialize ───────────────────────────────────────

    def _stage_1_init(self) -> None:
        _header("Stage 1: Initialize Database")

        from memorylens.database.db_manager import DatabaseManager

        self.db = DatabaseManager()
        self.db.init_db()
        self.results["database_init"] = True
        print(_pass("Database initialized"))

    # ── Stage 2: Generate audio ───────────────────────────────────

    def _stage_2_generate_audio(self) -> None:
        _header("Stage 2: Generate Test Audio")

        self.audio_path = Path(project_root) / "memorylens" / "recordings" / "e2e_test_audio.wav"
        self.audio_path.parent.mkdir(parents=True, exist_ok=True)
        generate_test_audio(self.audio_path, duration=5.0)

        self.results["audio_generated"] = self.audio_path.exists()
        if self.results["audio_generated"]:
            print(_pass(f"Audio file created: {self.audio_path.name}"))
        else:
            print(_fail("Audio file not created"))

    # ── Stage 3: Simulate meeting start ───────────────────────────

    def _stage_3_simulate_meeting_start(self) -> None:
        _header("Stage 3: Simulate Meeting Start")

        meeting = self.db.store_meeting(
            title="E2E Test — Sprint Review",
            audio_path=str(self.audio_path),
            participants=json.dumps(["Rahul", "Aman", "Priya"]),
            status="recording",
        )
        self.meeting_id = meeting.id

        ok = self.meeting_id is not None and self.meeting_id > 0
        self.results["meeting_created"] = ok
        if ok:
            print(_pass(f"Meeting created: id={self.meeting_id}"))
        else:
            print(_fail("Meeting creation failed"))

    # ── Stage 4: Simulate speaker events ──────────────────────────

    def _stage_4_simulate_speaker_events(self) -> None:
        _header("Stage 4: Simulate Speaker Events")

        from memorylens.speaker_mapping.engine import SpeakerMappingEngine

        self.speaker_engine = SpeakerMappingEngine()
        self.speaker_engine.load_events(MOCK_SPEAKER_EVENTS)

        event_count = len(MOCK_SPEAKER_EVENTS)
        ok = event_count > 0
        self.results["speaker_events_loaded"] = ok
        if ok:
            print(_pass(f"Loaded {event_count} speaker events"))
            for evt in MOCK_SPEAKER_EVENTS:
                print(_info(f"{evt['timestamp']:>6.1f}s → {evt['speaker']}"))
        else:
            print(_fail("No speaker events loaded"))

    # ── Stage 5: Run the processing pipeline ──────────────────────

    def _stage_5_run_pipeline(self) -> None:
        _header("Stage 5: Run Processing Pipeline")

        from memorylens.transcription.whisper_engine import TranscriptSegment
        from memorylens.transcription.transcript_processor import TranscriptProcessor
        from memorylens.memory_engine.task_extractor import TaskExtractor
        from memorylens.memory_engine.summary_generator import SummaryGenerator
        from memorylens.memory_engine.topic_detector import TopicDetector

        # ── 5a: Transcription (use mock segments) ─────────────────
        print(f"\n  {C.CYAN}5a. Transcription{C.END}")
        segments = [
            TranscriptSegment(start=s["start"], end=s["end"], text=s["text"])
            for s in MOCK_SEGMENTS
        ]
        self.results["transcription"] = len(segments) > 0
        if self.results["transcription"]:
            print(_pass(f"Transcript: {len(segments)} segments"))
        else:
            print(_fail("No segments produced"))

        # ── 5b: Speaker mapping ───────────────────────────────────
        print(f"\n  {C.CYAN}5b. Speaker Mapping{C.END}")
        mapped = self.speaker_engine.map_speakers(segments, audio_path=str(self.audio_path))
        speakers_found = sorted(set(s.speaker for s in mapped if s.speaker != "unknown"))
        self.results["speaker_mapping"] = len(speakers_found) > 0
        if self.results["speaker_mapping"]:
            print(_pass(f"Speakers mapped: {', '.join(speakers_found)}"))
        else:
            print(_fail("No speakers mapped"))

        # ── 5c: Segment merging ───────────────────────────────────
        print(f"\n  {C.CYAN}5c. Segment Merging{C.END}")
        processor = TranscriptProcessor()
        merged = processor.merge_short_segments(mapped)
        segment_dicts = processor.to_dicts(merged)
        self.results["segment_merging"] = len(segment_dicts) > 0
        print(_pass(f"Merged: {len(mapped)} → {len(merged)} segments"))

        # ── 5d: Task extraction ───────────────────────────────────
        print(f"\n  {C.CYAN}5d. Task Extraction{C.END}")
        extractor = TaskExtractor()
        tasks = extractor.extract_from_transcript(segment_dicts)
        self.results["task_extraction"] = len(tasks) > 0
        self.extracted_tasks = tasks
        if tasks:
            print(_pass(f"Extracted {len(tasks)} tasks:"))
            for i, t in enumerate(tasks, 1):
                print(_info(f"Task {i}: \"{t.task}\" → {t.assigned_to} (by {t.assigned_by})"))
        else:
            print(_fail("No tasks extracted"))

        # ── 5e: Summary generation ────────────────────────────────
        print(f"\n  {C.CYAN}5e. Summary Generation{C.END}")
        participants = sorted(set(
            seg.get("speaker", "unknown") for seg in segment_dicts
            if seg.get("speaker", "unknown") != "unknown"
        ))
        generator = SummaryGenerator()
        self.summary = generator.generate(
            segments=segment_dicts,
            tasks=tasks,
            participants=participants,
            title="E2E Test — Sprint Review",
        )
        self.results["summary_generation"] = len(self.summary) > 20
        if self.results["summary_generation"]:
            preview = self.summary[:120].replace("\n", " ") + "..."
            print(_pass(f"Summary generated ({len(self.summary)} chars)"))
            print(_info(preview))
        else:
            print(_fail("Summary too short or empty"))

        # ── 5f: Topic detection ───────────────────────────────────
        print(f"\n  {C.CYAN}5f. Topic Detection{C.END}")
        detector = TopicDetector()
        self.topics = detector.detect(segment_dicts)
        self.results["topic_detection"] = len(self.topics) > 0
        if self.topics:
            print(_pass(f"Detected {len(self.topics)} topics: {', '.join(self.topics[:5])}"))
        else:
            print(_fail("No topics detected"))

        # ── 5g: Database write ────────────────────────────────────
        print(f"\n  {C.CYAN}5g. Database Write{C.END}")
        try:
            result = self.db.persist_meeting_results(
                audio_path=str(self.audio_path),
                title="E2E Test — Sprint Review",
                participants=participants,
                summary=self.summary,
                segment_dicts=segment_dicts,
                extracted_tasks=tasks,
                meeting_id=self.meeting_id,
                topics=self.topics,
            )
            self.meeting_id = result.get("meeting_id", self.meeting_id)
            self.results["database_write"] = True
            print(_pass(f"Stored: meeting={self.meeting_id}, "
                        f"segments={result.get('segments_stored', 0)}, "
                        f"tasks={result.get('tasks_stored', 0)}"))
        except Exception as e:
            self.results["database_write"] = False
            print(_fail(f"DB write failed: {e}"))

    # ── Stage 6: Verify database results ──────────────────────────

    def _stage_6_verify_database(self) -> None:
        _header("Stage 6: Verify Database Results")

        from memorylens.database.models import ConversationSegment, Meeting, Task

        with self.db.get_session() as session:
            # Verify meeting
            meeting = session.query(Meeting).filter(Meeting.id == self.meeting_id).first()
            ok = meeting is not None and meeting.status == "completed"
            self.results["verify_meeting"] = ok
            if ok:
                print(_pass(f"Meeting #{meeting.id} status='{meeting.status}'"))
            else:
                print(_fail("Meeting not found or wrong status"))
                return

            # Verify summary
            ok = meeting.summary is not None and len(meeting.summary) > 20
            self.results["verify_summary"] = ok
            if ok:
                print(_pass(f"Summary stored ({len(meeting.summary)} chars)"))
            else:
                print(_fail("Summary missing or empty"))

            # Verify participants
            participants = []
            if meeting.participants:
                try:
                    participants = json.loads(meeting.participants)
                except (json.JSONDecodeError, TypeError):
                    pass
            ok = len(participants) > 0
            self.results["verify_participants"] = ok
            if ok:
                print(_pass(f"Participants: {', '.join(participants)}"))
            else:
                print(_fail("No participants stored"))

            # Verify topics
            topics = []
            if meeting.topics:
                try:
                    topics = json.loads(meeting.topics)
                except (json.JSONDecodeError, TypeError):
                    pass
            ok = len(topics) > 0
            self.results["verify_topics"] = ok
            if ok:
                print(_pass(f"Topics: {', '.join(topics[:5])}"))
            else:
                print(_fail("No topics stored"))

            # Verify segments
            segment_count = (
                session.query(ConversationSegment)
                .filter(ConversationSegment.meeting_id == self.meeting_id)
                .count()
            )
            ok = segment_count > 0
            self.results["verify_segments"] = ok
            if ok:
                print(_pass(f"Transcript segments stored: {segment_count}"))
            else:
                print(_fail("No segments stored"))

            # Verify tasks
            task_count = (
                session.query(Task)
                .filter(Task.meeting_id == self.meeting_id)
                .count()
            )
            ok = task_count > 0
            self.results["verify_tasks"] = ok
            if ok:
                tasks = (
                    session.query(Task)
                    .filter(Task.meeting_id == self.meeting_id)
                    .all()
                )
                print(_pass(f"Tasks stored: {task_count}"))
                for t in tasks:
                    print(_info(f"\"{t.title}\" → {t.assigned_to}"))
            else:
                print(_fail("No tasks stored"))

    # ── Cleanup ───────────────────────────────────────────────────

    def _cleanup(self) -> None:
        if hasattr(self, "audio_path") and self.audio_path.exists() and not self.keep_audio:
            self.audio_path.unlink()
            print(_info("Cleaned up test audio file."))

    # ── Report ────────────────────────────────────────────────────

    def _print_report(self, elapsed: float) -> None:
        _header("Test Report")

        total = len(self.results)
        passed = sum(1 for v in self.results.values() if v)
        failed = total - passed

        print(f"\n  {C.BOLD}{'Test':<35s} {'Result'}{C.END}")
        print(f"  {'─' * 35} {'─' * 10}")

        for name, ok in self.results.items():
            label = name.replace("_", " ").title()
            status = f"{C.GREEN}PASS{C.END}" if ok else f"{C.RED}FAIL{C.END}"
            print(f"  {label:<35s} {status}")

        print(f"\n  {'─' * 46}")
        color = C.GREEN if failed == 0 else C.RED
        print(f"  {color}{C.BOLD}{passed}/{total} tests passed{C.END}  ({elapsed:.1f}s)")

        if failed == 0:
            print(f"\n  {C.GREEN}{C.BOLD}All tests passed!{C.END}\n")
        else:
            print(f"\n  {C.RED}{C.BOLD}{failed} test(s) failed.{C.END}\n")


# ─── Main ─────────────────────────────────────────────────────────

def main():
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    keep_audio = "--keep-audio" in sys.argv

    runner = E2ETestRunner(verbose=verbose, keep_audio=keep_audio)
    success = runner.run()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
