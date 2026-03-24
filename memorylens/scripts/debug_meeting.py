#!/usr/bin/env python
"""
MemoryLens CLI Debug Tool.

Inspect a meeting's full data: summary, participants, tasks,
transcript segments, and speaker timeline.

Usage::

    python scripts/debug_meeting.py <meeting_id>
    python scripts/debug_meeting.py 1
    python scripts/debug_meeting.py --list          # list all meetings
"""

import json
import sys
from pathlib import Path

# Ensure memorylens is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from memorylens.database.db_manager import DatabaseManager
from memorylens.database.models import ConversationSegment, Meeting, Task
from memorylens.shared.utils import format_timestamp


# ─── Colors ───────────────────────────────────────────────────────

class C:
    """ANSI color codes for terminal output."""
    HEADER = "\033[95m"
    BLUE = "\033[94m"
    CYAN = "\033[96m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    END = "\033[0m"


def _divider(title: str = "", char: str = "─", width: int = 70) -> str:
    if title:
        padding = (width - len(title) - 2) // 2
        return f"\n{C.DIM}{char * padding}{C.END} {C.BOLD}{C.CYAN}{title}{C.END} {C.DIM}{char * padding}{C.END}"
    return f"{C.DIM}{char * width}{C.END}"


def _label(key: str, value: str) -> str:
    return f"  {C.BOLD}{key:<18s}{C.END} {value}"


# ─── List meetings ────────────────────────────────────────────────

def list_all_meetings(db: DatabaseManager) -> None:
    """Print a table of all meetings."""
    meetings = db.list_meetings(limit=100)
    if not meetings:
        print(f"\n{C.YELLOW}No meetings found in database.{C.END}")
        return

    print(_divider("All Meetings"))
    print(f"\n  {C.BOLD}{'ID':<6} {'Date':<22} {'Status':<12} {'Title'}{C.END}")
    print(f"  {'─'*6} {'─'*22} {'─'*12} {'─'*30}")

    for m in meetings:
        date_str = m.date.strftime("%Y-%m-%d %H:%M") if m.date else "—"
        title = m.title or "Untitled"
        status_color = C.GREEN if m.status == "completed" else C.YELLOW
        print(f"  {m.id:<6} {date_str:<22} {status_color}{m.status:<12}{C.END} {title}")

    print(f"\n  {C.DIM}Total: {len(meetings)} meetings{C.END}\n")


# ─── Debug a single meeting ──────────────────────────────────────

def debug_meeting(db: DatabaseManager, meeting_id: int) -> None:
    """Print comprehensive debug info for a meeting."""

    with db.get_session() as session:
        meeting = session.query(Meeting).filter(Meeting.id == meeting_id).first()

        if not meeting:
            print(f"\n{C.RED}Error: Meeting #{meeting_id} not found.{C.END}")
            sys.exit(1)

        # ── Header ────────────────────────────────────────────────
        print(f"\n{C.BOLD}{C.HEADER}{'═' * 70}{C.END}")
        print(f"{C.BOLD}{C.HEADER}  MemoryLens Debug — Meeting #{meeting.id}{C.END}")
        print(f"{C.BOLD}{C.HEADER}{'═' * 70}{C.END}")

        # ── Meeting info ──────────────────────────────────────────
        print(_divider("Meeting Info"))
        print(_label("ID:", str(meeting.id)))
        print(_label("Title:", meeting.title or "Untitled"))
        print(_label("Date:", meeting.date.strftime("%Y-%m-%d %H:%M:%S") if meeting.date else "—"))
        print(_label("Status:", meeting.status or "—"))
        print(_label("Audio:", meeting.audio_path or "—"))

        # ── Participants ──────────────────────────────────────────
        print(_divider("Participants"))
        participants = []
        if meeting.participants:
            try:
                participants = json.loads(meeting.participants)
            except (json.JSONDecodeError, TypeError):
                participants = [meeting.participants]

        if participants:
            for i, name in enumerate(participants, 1):
                print(f"  {C.GREEN}{i}.{C.END} {name}")
        else:
            print(f"  {C.DIM}No participants recorded.{C.END}")

        # ── Summary ───────────────────────────────────────────────
        print(_divider("Meeting Summary"))
        if meeting.summary:
            # Wrap long summary text
            summary = meeting.summary
            for line in summary.split("\n"):
                print(f"  {line}")
        else:
            print(f"  {C.DIM}No summary generated.{C.END}")

        # ── Topics ────────────────────────────────────────────────
        print(_divider("Detected Topics"))
        topics = []
        if meeting.topics:
            try:
                topics = json.loads(meeting.topics)
            except (json.JSONDecodeError, TypeError):
                topics = [meeting.topics]

        if topics:
            for i, topic in enumerate(topics, 1):
                print(f"  {C.CYAN}{i}.{C.END} {topic}")
        else:
            print(f"  {C.DIM}No topics detected.{C.END}")

        # ── Tasks ─────────────────────────────────────────────────
        print(_divider("Detected Tasks"))
        tasks = (
            session.query(Task)
            .filter(Task.meeting_id == meeting_id)
            .order_by(Task.id)
            .all()
        )

        if tasks:
            for i, task in enumerate(tasks, 1):
                status_color = C.GREEN if task.status == "completed" else C.YELLOW
                print(f"\n  {C.BOLD}Task {i}:{C.END}")
                print(_label("  Title:", task.title or "—"))
                print(_label("  Assigned to:", task.assigned_to or "—"))
                print(_label("  Assigned by:", task.assigned_by or "—"))
                print(_label("  Deadline:", task.deadline or "—"))
                print(_label("  Status:", f"{status_color}{task.status or '—'}{C.END}"))
        else:
            print(f"  {C.DIM}No tasks detected.{C.END}")

        # ── Transcript segments ───────────────────────────────────
        print(_divider("Transcript Segments"))
        segments = (
            session.query(ConversationSegment)
            .filter(ConversationSegment.meeting_id == meeting_id)
            .order_by(ConversationSegment.timestamp_start)
            .all()
        )

        if segments:
            print(f"  {C.DIM}Total: {len(segments)} segments{C.END}\n")
            for seg in segments:
                ts_start = format_timestamp(seg.timestamp_start)
                ts_end = format_timestamp(seg.timestamp_end)
                speaker_color = C.CYAN
                text = seg.text
                if len(text) > 120:
                    text = text[:120] + "..."
                print(f"  {C.DIM}[{ts_start} → {ts_end}]{C.END} {speaker_color}{seg.speaker:<12s}{C.END} {text}")
        else:
            print(f"  {C.DIM}No transcript segments found.{C.END}")

        # ── Speaker timeline ──────────────────────────────────────
        print(_divider("Speaker Timeline"))
        if segments:
            # Build timeline from segments
            timeline: list[dict] = []
            current_speaker = None
            current_start = 0.0

            for seg in segments:
                if seg.speaker != current_speaker:
                    if current_speaker is not None:
                        timeline.append({
                            "speaker": current_speaker,
                            "start": current_start,
                            "end": seg.timestamp_start,
                        })
                    current_speaker = seg.speaker
                    current_start = seg.timestamp_start

            # Close last entry
            if current_speaker and segments:
                timeline.append({
                    "speaker": current_speaker,
                    "start": current_start,
                    "end": segments[-1].timestamp_end,
                })

            if timeline:
                # Print timeline bars
                total_duration = segments[-1].timestamp_end - segments[0].timestamp_start
                bar_width = 40

                print(f"  {C.DIM}Duration: {total_duration:.1f}s{C.END}\n")
                for entry in timeline:
                    duration = entry["end"] - entry["start"]
                    bar_len = max(1, int((duration / total_duration) * bar_width)) if total_duration > 0 else 1
                    ts_s = format_timestamp(entry["start"])
                    ts_e = format_timestamp(entry["end"])
                    bar = "█" * bar_len
                    print(
                        f"  {C.DIM}[{ts_s} → {ts_e}]{C.END} "
                        f"{C.CYAN}{entry['speaker']:<12s}{C.END} "
                        f"{C.GREEN}{bar}{C.END} "
                        f"{C.DIM}({duration:.1f}s){C.END}"
                    )

                # Speaker stats
                print(f"\n  {C.BOLD}Speaker Stats:{C.END}")
                stats: dict[str, float] = {}
                for entry in timeline:
                    dur = entry["end"] - entry["start"]
                    stats[entry["speaker"]] = stats.get(entry["speaker"], 0.0) + dur

                for speaker, total in sorted(stats.items(), key=lambda x: x[1], reverse=True):
                    pct = (total / total_duration * 100) if total_duration > 0 else 0
                    print(f"    {speaker:<12s} {total:>7.1f}s  ({pct:.0f}%)")
            else:
                print(f"  {C.DIM}Could not reconstruct timeline.{C.END}")
        else:
            print(f"  {C.DIM}No segments — cannot build timeline.{C.END}")

        # ── Footer ────────────────────────────────────────────────
        print(f"\n{C.DIM}{'─' * 70}{C.END}")
        seg_count = len(segments)
        task_count = len(tasks)
        print(
            f"  {C.DIM}Meeting #{meeting.id} | "
            f"{len(participants)} participants | "
            f"{seg_count} segments | "
            f"{task_count} tasks | "
            f"{len(topics)} topics{C.END}"
        )
        print(f"{C.DIM}{'─' * 70}{C.END}\n")


# ─── Main ─────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print(f"""
{C.BOLD}MemoryLens Debug Tool{C.END}

{C.BOLD}Usage:{C.END}
  python scripts/debug_meeting.py <meeting_id>   Debug a specific meeting
  python scripts/debug_meeting.py --list          List all meetings

{C.BOLD}Examples:{C.END}
  python scripts/debug_meeting.py 1
  python scripts/debug_meeting.py --list
""")
        sys.exit(1)

    db = DatabaseManager()
    db.init_db()

    arg = sys.argv[1]

    if arg in ("--list", "-l", "list"):
        list_all_meetings(db)
    else:
        try:
            meeting_id = int(arg)
        except ValueError:
            print(f"\n{C.RED}Error: '{arg}' is not a valid meeting ID.{C.END}")
            sys.exit(1)
        debug_meeting(db, meeting_id)


if __name__ == "__main__":
    main()
