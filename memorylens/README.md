# MemoryLens

> **Local-first AI meeting memory assistant** — Records meetings, transcribes them, extracts tasks and commitments, and stores a searchable memory of conversations.

---

## 🎯 Overview

MemoryLens runs **entirely on your computer**. No meeting data is sent to external servers.

- **Record** system audio during meetings (Google Meet, Zoom, Teams)
- **Transcribe** with Faster-Whisper (local speech-to-text)
- **Identify speakers** using browser extension signals + voice anchoring
- **Extract tasks** like *"Aman please finish the security audit by Friday"*
- **Search** past conversations with natural language queries
- **Track people** — who you met, what was discussed, tasks assigned

---

## 🏗️ Architecture

```
Meeting Platform (Google Meet / Zoom / Teams)
       ↓
Browser Extension  →  sends speaker events via HTTP
       ↓
┌──────────────────────────────────────────────┐
│            MemoryLens Desktop Agent          │
│                                              │
│  ┌──────────┐  ┌──────────────┐  ┌────────┐ │
│  │  Audio   │→ │ Transcription│→ │ Speaker│ │
│  │ Recorder │  │  (Whisper)   │  │ Mapper │ │
│  └──────────┘  └──────────────┘  └────────┘ │
│        ↓              ↓              ↓       │
│  ┌──────────────────────────────────────────┐│
│  │          Memory Engine                   ││
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ││
│  │  │  Task    │ │ Summary  │ │ Meeting  │ ││
│  │  │Extractor │ │Generator │ │Processor │ ││
│  │  └──────────┘ └──────────┘ └──────────┘ ││
│  └──────────────────────────────────────────┘│
│        ↓                                     │
│  ┌──────────────┐  ┌───────────────┐         │
│  │   SQLite DB  │  │ Semantic Search│        │
│  └──────────────┘  └───────────────┘         │
│        ↓                                     │
│  ┌──────────────┐                            │
│  │  FastAPI     │  ← REST API (port 8000)    │
│  └──────────────┘                            │
└──────────────────────────────────────────────┘
```

---

## 📁 Project Structure

```
memorylens/
├── api/                    # FastAPI server and routes
│   ├── server.py           # App factory, lifespan, middleware
│   └── routes.py           # All API endpoints
├── audio/                  # Audio recording
│   ├── recorder.py         # System audio capture
│   └── audio_manager.py    # Recording lifecycle manager
├── transcription/          # Speech-to-text
│   ├── whisper_engine.py   # Faster-Whisper wrapper
│   └── transcript_processor.py
├── diarization/            # Speaker separation
│   └── speaker_splitter.py # Placeholder for voice diarization
├── speaker_mapping/        # Speaker identification
│   ├── active_speaker_mapper.py  # Extension event → speaker
│   ├── anchoring_engine.py       # "Hi, I'm Rahul" detection
│   └── confirmation_manager.py   # First-meeting confirmation
├── memory_engine/          # Core processing
│   ├── meeting_processor.py      # Full pipeline orchestrator
│   ├── task_extractor.py         # Rule-based task extraction
│   └── summary_generator.py     # Meeting summary generation
├── search/                 # Search capabilities
│   ├── semantic_search.py  # Embedding + cosine similarity
│   └── query_engine.py     # Hybrid text + semantic search
├── database/               # Data persistence
│   ├── models.py           # SQLAlchemy ORM models
│   └── db_manager.py       # CRUD operations
├── config/                 # Configuration
│   └── settings.py         # Pydantic settings (env vars)
├── extension_api/          # Browser extension interface
│   ├── events.py           # Pydantic event models
│   └── event_handler.py    # Event dispatcher
├── shared/                 # Shared utilities
│   ├── logging.py          # Structured logging
│   └── utils.py            # Helper functions
├── agent/                  # Agent container
├── scripts/
│   └── run_agent.py        # Entry point
├── requirements.txt
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- Python 3.10+
- (Optional) A working microphone or system audio capture

### Installation

```bash
cd memorylens
pip install -r requirements.txt
```

### Run the Agent

```bash
python scripts/run_agent.py
```

The server starts at **http://localhost:8000**.

Open **http://localhost:8000/docs** for the interactive Swagger UI.

---

## 📡 API Endpoints

| Method | Endpoint          | Description                          |
|--------|-------------------|--------------------------------------|
| GET    | `/`               | Health check                         |
| POST   | `/meeting/start`  | Start recording a meeting            |
| POST   | `/meeting/end`    | Stop recording and process meeting   |
| POST   | `/speaker/event`  | Receive browser extension event      |
| GET    | `/meetings`       | List all meetings                    |
| GET    | `/tasks`          | List extracted tasks                 |
| GET    | `/people`         | List known people                    |
| POST   | `/search`         | Search past conversations            |

---

## 🌐 Browser Extension Communication

The browser extension communicates with MemoryLens via HTTP POST to `http://localhost:8000/speaker/event`.

### Example: Speaker Change Event

```json
{
  "event": "speaker_change",
  "speaker": "Rahul",
  "timestamp": 1023
}
```

### Example: Meeting Detected

```json
{
  "event": "meeting_detected",
  "platform": "googlemeet",
  "meeting_url": "https://meet.google.com/abc-defg-hij",
  "participants": ["Rahul", "Priya", "Aman"]
}
```

### Example: Meeting Ended

```json
{
  "event": "meeting_ended",
  "duration": 3600.0
}
```

---

## ⚙️ Configuration

All settings can be overridden via environment variables prefixed with `MEMORYLENS_`:

| Variable                        | Default         | Description                        |
|---------------------------------|-----------------|------------------------------------|
| `MEMORYLENS_SECRET_KEY`         | *(required)*    | JWT signing secret — **change this**|
| `MEMORYLENS_API_HOST`           | `127.0.0.1`     | API bind address                   |
| `MEMORYLENS_API_PORT`           | `8000`          | API port                           |
| `MEMORYLENS_WHISPER_MODEL_SIZE` | `base`          | Whisper model size                 |
| `MEMORYLENS_WHISPER_DEVICE`     | `cpu`           | `cpu` or `cuda`                    |
| `MEMORYLENS_DATABASE_PATH`      | `memorylens.db` | SQLite database path               |
| `MEMORYLENS_LOG_LEVEL`          | `INFO`          | Logging level                      |
| `MEMORYLENS_USE_OLLAMA`         | `false`         | Enable Ollama LLM                  |

Copy `.env.example` → `.env` and set your own `MEMORYLENS_SECRET_KEY`.

---

## 🔒 Privacy

- All processing is **local** — audio, transcription, and LLM inference run on your machine.
- No data is sent to external servers unless you opt in to an API-based model.
- The database (`memorylens.db`) is a local SQLite file.

---

## 🗂️ Database Models

| Model               | Description                            |
|----------------------|----------------------------------------|
| `Person`             | People MemoryLens knows about          |
| `Meeting`            | Recorded meetings with summaries       |
| `ConversationSegment`| Timestamped transcript segments        |
| `Task`               | Extracted tasks with assignments       |
| `VoiceProfile`       | Voice embeddings for speaker ID        |

---

## 🛣️ Roadmap

- [ ] Real speaker diarization (pyannote.audio)
- [ ] LLM-powered task extraction (Ollama)
- [ ] Real semantic embeddings (sentence-transformers)
- [ ] Browser extension (Chrome/Firefox)
- [ ] Dashboard UI
- [ ] Conversation replay with audio clips

---

## 📄 License

Private project. All rights reserved.
