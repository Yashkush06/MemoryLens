Project Name

MemoryLens

Vision

MemoryLens is a local-first AI assistant that records meetings, extracts tasks and commitments, and builds a searchable memory of conversations with people.

The system prioritizes:

privacy (local processing)

structured conversation memory

task tracking from meetings

Core Problem

Professionals often forget:

what someone promised

who was assigned a task

what was discussed in past meetings

MemoryLens solves this by creating a structured memory of conversations.

Core Features
1 Meeting Recording

Record system audio during meetings.

Supported platforms:

Google Meet

Zoom

Microsoft Teams

Output:

meeting_audio.wav
2 Transcription

Convert meeting audio to text using a local model.

Pipeline:

Audio → Whisper → Transcript

Example output:

10:23 Rahul: Aman please finish the security audit by Friday
10:24 Priya: I'll handle the UI redesign
3 Speaker Identification

Speaker identity is determined using a hybrid approach.

Signals used:

1 Active speaker UI detection
2 Speaker diarization
3 Speaker anchoring phrases
4 First-meeting confirmation

Example result:

Rahul:
Aman please finish the security audit by Friday

Priya:
I'll handle the UI redesign
4 Task Extraction

The system extracts structured tasks from conversations.

Example:

Input transcript:

Rahul: Aman please finish the security audit by Friday

Extracted output:

Task: Security audit
Assigned by: Rahul
Assigned to: Aman
Deadline: Friday
5 Meeting Summary

Generate summaries for each meeting.

Example:

Meeting Summary

Participants:
Rahul
Priya
Aman

Tasks detected:
Security audit → Aman
UI redesign → Priya
6 People Profiles

Each person gets a profile containing:

meetings attended

tasks assigned

conversation history

Example:

Rahul

Meetings: 12
Tasks assigned: 5

Recent discussions:
API optimization
Security audit
7 Semantic Search

Users can query past conversations.

Example queries:

What did Rahul promise last week?
Who is responsible for the security audit?

The system searches stored conversations and returns answers.

8 Conversation Replay

Users can replay exact moments in meetings.

Stored data:

timestamp
speaker
text
audio clip

Example:

10:23 Rahul:
Aman please finish the security audit by Friday
System Architecture
Meeting Platform
      ↓
Browser Extension
      ↓
Desktop Agent
      ↓
Audio Processing
      ↓
Transcription
      ↓
Speaker Mapping
      ↓
Memory Extraction
      ↓
Database
      ↓
Dashboard
Technical Stack
Desktop Agent

Language:

Python

Framework:

FastAPI

Responsibilities:

audio capture

transcription

memory extraction

database storage

Browser Extension

Language:

JavaScript

Responsibilities:

detect meetings

detect active speaker

send events to agent

AI Models

Speech-to-text:

Faster-Whisper

Local LLM:

Llama / Mistral (via Ollama)
Database

Local storage:

SQLite

Tables:

people
meetings
tasks
conversations
voice_profiles
Data Flow
Meeting starts
↓
Extension detects meeting
↓
Agent records audio
↓
Meeting ends
↓
Transcription
↓
Speaker mapping
↓
Task extraction
↓
Memory stored
↓
Dashboard updated
Privacy Design

MemoryLens runs locally by default.

Optional modes:

1 Local AI models
2 User-provided API key

No meeting data is sent to public servers.