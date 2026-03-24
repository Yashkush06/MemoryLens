#!/usr/bin/env python3
"""
MemoryLens — Process a recorded meeting from the command line.

Usage:
    python scripts/process_recording.py recordings/test_meeting.wav
    python scripts/process_recording.py recordings/test_meeting.wav --title "Sprint Review"
    python scripts/process_recording.py recordings/test_meeting.wav --verbose

This script:
    1. Runs the full meeting processing pipeline on the given audio file
    2. Prints the generated summary
    3. Shows all detected tasks
    4. Confirms that results were stored in the database
"""

import argparse
import sys
import time
from pathlib import Path

# Ensure the project root is on sys.path
project_root = Path(__file__).resolve().parent.parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from memorylens.config.settings import settings
from memorylens.database.db_manager import DatabaseManager
from memorylens.memory_engine.meeting_processor import MeetingProcessor
from memorylens.shared.logging import get_logger
from memorylens.shared.utils import ensure_directory

logger = get_logger("cli.process_recording")


# ─── Pretty printing helpers ─────────────────────────────────────

def _header(text: str) -> None:
    """Print a styled section header."""
    width = 60
    print()
    print("━" * width)
    print(f"  {text}")
    print("━" * width)


def _kv(key: str, value: str, indent: int = 2) -> None:
    """Print a key-value pair."""
    padding = " " * indent
    print(f"{padding}{key:.<30s} {value}")


def _print_summary(result: dict) -> None:
    """Print the meeting summary."""
    _header("📝  MEETING SUMMARY")

    summary = result.get("summary", "No summary generated.")
    print()
    for line in summary.strip().split("\n"):
        print(f"  {line}")
    print()


def _print_tasks(result: dict) -> None:
    """Print detected tasks."""
    _header("✅  DETECTED TASKS")

    tasks = result.get("tasks", [])
    if not tasks:
        print("\n  No tasks detected.\n")
        return

    print()
    for i, task in enumerate(tasks, 1):
        title = task.get("task", task.get("title", "Unknown"))
        assigned_to = task.get("assigned_to", "—")
        assigned_by = task.get("assigned_by", "—")
        deadline = task.get("deadline") or "—"
        confidence = task.get("confidence", 0.0)

        print(f"  Task {i}:")
        print(f"    Title ......... {title}")
        print(f"    Assigned to ... {assigned_to}")
        print(f"    Assigned by ... {assigned_by}")
        print(f"    Deadline ...... {deadline}")
        print(f"    Confidence .... {confidence:.0%}")
        print()


def _print_participants(result: dict) -> None:
    """Print discovered participants."""
    participants = result.get("participants", [])
    if participants:
        _header("👥  PARTICIPANTS")
        print()
        for name in participants:
            print(f"    • {name}")
        print()


def _print_db_confirmation(result: dict) -> None:
    """Print database storage confirmation."""
    _header("💾  DATABASE STORAGE")
    print()
    _kv("Meeting ID", str(result.get("meeting_id", "—")))
    _kv("Segments stored", str(result.get("segments_count", 0)))
    _kv("Tasks stored", str(result.get("tasks_count", 0)))
    _kv("Participants", str(len(result.get("participants", []))))
    print()


def _print_timings(result: dict) -> None:
    """Print per-stage timing breakdown."""
    timings = result.get("timings", {})
    if not timings:
        return

    _header("⏱️  PROCESSING TIMES")
    print()
    for stage, duration in timings.items():
        if stage == "total":
            continue
        _kv(stage, f"{duration:.2f}s")

    total = timings.get("total")
    if total:
        print(f"\n  {'Total':.<30s} {total:.2f}s")
    print()


# ─── Main ─────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="MemoryLens — Process a recorded meeting audio file.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python scripts/process_recording.py recordings/test_meeting.wav
  python scripts/process_recording.py meeting.wav --title "Sprint Review"
  python scripts/process_recording.py meeting.wav --verbose
        """,
    )
    parser.add_argument(
        "audio_file",
        type=str,
        help="Path to the meeting audio file (WAV format).",
    )
    parser.add_argument(
        "--title",
        type=str,
        default=None,
        help="Optional meeting title.",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose logging output.",
    )

    args = parser.parse_args()

    audio_path = Path(args.audio_file).resolve()

    # ── Banner ────────────────────────────────────────────────────
    print()
    print("╔══════════════════════════════════════════════════════════╗")
    print("║       MemoryLens — Meeting Processing CLI               ║")
    print("╚══════════════════════════════════════════════════════════╝")
    print()
    _kv("Audio file", str(audio_path))
    _kv("Title", args.title or "(auto-generated)")
    _kv("Database", settings.database_url)
    _kv("Whisper model", f"{settings.whisper_model_size} ({settings.whisper_device})")

    # ── Validate audio file ───────────────────────────────────────
    if not audio_path.exists():
        print(f"\n  ❌  Audio file not found: {audio_path}")
        sys.exit(1)

    file_size_mb = audio_path.stat().st_size / (1024 * 1024)
    _kv("File size", f"{file_size_mb:.2f} MB")

    # ── Initialize database ───────────────────────────────────────
    print("\n  Initializing database...")
    db_manager = DatabaseManager()
    db_manager.init_db()
    print("  ✓ Database ready.")

    # ── Run pipeline ──────────────────────────────────────────────
    processor = MeetingProcessor(db_manager=db_manager)

    print("\n  🔄 Processing meeting... (this may take a while)\n")
    start_time = time.time()

    try:
        result = processor.process_meeting(
            audio_path=str(audio_path),
            title=args.title,
        )
    except FileNotFoundError as e:
        print(f"\n  ❌  {e}")
        sys.exit(1)
    except RuntimeError as e:
        print(f"\n  ❌  Pipeline error: {e}")
        sys.exit(1)

    elapsed = time.time() - start_time
    print(f"  ✓ Processing completed in {elapsed:.1f} seconds.")

    # ── Print results ─────────────────────────────────────────────
    _print_participants(result)
    _print_summary(result)
    _print_tasks(result)
    _print_db_confirmation(result)
    _print_timings(result)

    # ── Final confirmation ────────────────────────────────────────
    meeting_id = result.get("meeting_id")
    if meeting_id:
        # Verify the meeting exists in the database
        meeting = db_manager.get_meeting(meeting_id)
        if meeting:
            print(f"  ✓ Meeting #{meeting_id} confirmed in database (status: {meeting.status}).")
        else:
            print(f"  ⚠ Meeting #{meeting_id} could not be verified in database.")
    else:
        print("  ⚠ No meeting ID returned — database storage may have failed.")

    print()
    print("  Done. Run the server to query this meeting via the API:")
    print("    python scripts/run_agent.py")
    print()


if __name__ == "__main__":
    main()
