# Evas — Voice-Controlled AI Desktop Agent

**Evas** is a personal AI assistant for Windows that you control by voice or text. It takes in natural-language requests, plans the steps and carries them out across your desktop and the web: email, calendar, jobs, browsing, code, notes and more. It comes with a React dashboard in the browser.

It is built on an LLM tool-calling loop with more than 20 action modules. Speech recognition runs locally, replies use neural voices in several languages, and anything risky such as sending, submitting or deleting runs only after you confirm it.

---

## Overview

| | |
|---|---|
| **Type** | Full-stack AI agent (Python backend + React web app) |
| **Interaction** | Voice (wake word, barge-in) or keyboard |
| **AI** | OpenAI GPT-4o or Groq (open models) with native tool calling and multi-step planning |
| **Platform** | Windows 10/11, Google Chrome |
| **Privacy** | Local speech-to-text and local embeddings. The API server listens on 127.0.0.1 only |

---

## Key Features

### 🎙️ Voice Interaction
- **Wake word** ("Hey Agent…") with a 20-second follow-up window, so conversations feel natural.
- **Barge-in**: start talking while the agent is speaking and it stops to listen.
- **Local speech-to-text** with faster-whisper, 3–4× faster than the original Whisper on CPU. Original Whisper is the fallback.
- **Neural text-to-speech** through Edge-TTS, with multilingual voices including Urdu. ElevenLabs and offline Windows SAPI are the fallbacks.

### 🧠 Intelligent Agent Core
- **Native LLM tool calling** with multi-step task chaining, for example: "find Python jobs in Lahore and email me the top 3".
- **Smart tool selection**: each request is sent only the tools it needs, which saves tokens and keeps it within rate limits.
- **Long-term memory**: remembers facts and preferences across restarts.
- **Voice-confirmed safety layer**: sending, submitting, inviting and deleting run only after you say "yes". This check runs outside the model, so text in a web page or email cannot trigger these actions.

### 📧 Gmail & 📅 Google Calendar (official APIs, OAuth 2.0)
- Gmail: inbox, read, search, compose with attachments, reply / reply-all, forward, labels, archive, star, trash and attachment download.
- Calendar: agenda, next event, create events with invitations, delete events.

### 💼 AI Job Assistant
- Searches LinkedIn jobs and scores each one against your CV (PDF/DOCX).
- Writes tailored cover letters as Word documents.
- Sends job alerts for new postings in the background. It never applies on your behalf.

### ⏰ Proactive Assistant
- Reminders announced on time, including recurring ones ("every weekday at 9").
- Spoken morning briefing covering the calendar, email, to-dos and reminders.

### 📝 Productivity
- To-dos, notes and **semantic note search** with ChromaDB: "money" finds your budget note.
- **Windows Sticky Notes** integration: list, read, search, create and delete notes, with automatic backups.
- Document Q&A and summaries for PDF and Word files.
- Translation, read aloud in a native-language voice.

### 💻 AI Coding Assistant
- Generates files or whole projects from a description, edits existing code and opens it in **VS Code**.
- Runs HTML previews in Chrome and reports console errors. Python and Node scripts run only after you confirm.
- Writes only inside the folders you allow.

### 🌍 Web & Browser Automation (Playwright)
- YouTube search, playback and controls (play, pause, next, volume).
- LinkedIn job and people search. Google, Amazon, eBay and Alibaba search. Form filling.
- **Google Maps**: routes between two places with distance and travel time, and place search.
- Web search, weather and site-specific actions such as the XpertDigi website.
- Uses its own Chrome profile, so your own browser is never touched.

### 🖥️ React Dashboard
- Chat interface with live progress over WebSockets (thinking, tool running, notifications).
- Animated voice **orb**, in-browser microphone recording and spoken replies.
- Side panels for to-dos, reminders, notes and sticky notes, plus a code card with live HTML preview.
- **Command palette**, resizable panels and **5 colour themes**: Dark, Light, Warm Sand, Violet Night and Midnight Blue.

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Language** | Python 3.10+, JavaScript (ES2022) |
| **LLM / AI** | OpenAI API (GPT-4o), Groq, LangChain, native function/tool calling |
| **Speech-to-Text** | faster-whisper, OpenAI Whisper, sounddevice, NumPy, SciPy |
| **Text-to-Speech** | Edge-TTS (neural), ElevenLabs, pyttsx3 (Windows SAPI), soundfile |
| **Vector Database** | ChromaDB with local embeddings |
| **Backend API** | FastAPI, Uvicorn, WebSockets |
| **Frontend** | React 18, Vite 6, CSS themes |
| **Browser Automation** | Playwright (Chrome), BeautifulSoup4, lxml, Requests, DuckDuckGo Search |
| **Google Integrations** | Gmail API, Google Calendar API, Google Routes API, OAuth 2.0 |
| **Documents** | pypdf, python-docx |
| **Tooling** | Rich (terminal UI), Loguru (logging), python-dotenv, unittest |

---

## Architecture

```
            ┌──────────────────────┐        ┌───────────────────────────┐
 Voice ───▶ │  Speech (STT / TTS)  │        │   React Dashboard (Vite)  │
            │  wake word, barge-in │        │  chat · orb · panels      │
            └──────────┬───────────┘        └─────────────┬─────────────┘
                       │                     REST + WebSocket (FastAPI)
                       ▼                                  ▼
            ┌───────────────────────────────────────────────────────────┐
            │  Agent brain: LLM tool-calling loop · planner · memory    │
            │  tool selection · confirmation gate · proactive scheduler │
            └──────────────────────────┬────────────────────────────────┘
                                       ▼
   Gmail · Calendar · LinkedIn/Jobs · YouTube · Maps · Browser · Code/VS Code
   Notes + ChromaDB · Sticky Notes · Documents · Translate · System · Files
```

```
Evas/
├── backend/        Python agent: brain, tools, speech, FastAPI server
│   ├── agent/      LLM client, tool-calling loop, planner, memory, scheduler
│   ├── actions/    20+ action modules (Gmail, Calendar, jobs, browser, code…)
│   ├── speech/     microphone, faster-whisper STT, neural TTS, wake word
│   ├── utils/      storage, ChromaDB vector store, logging
│   └── tests/      unit tests
├── frontend/       React + Vite dashboard
└── start.bat       starts backend and frontend, opens the app
```

---

## Getting Started

**Requirements:** Windows 10/11, Python 3.10+, Node.js 18+, Google Chrome, a microphone, and an OpenAI or Groq API key.

```bash
# 1. Backend
python -m venv venv
venv\Scripts\activate
pip install -r backend/requirements.txt
copy backend\.env.example backend\.env     # set LLM_PROVIDER and its API key

# 2. Frontend
cd frontend
npm install
```

**Run:** double-click `start.bat`. It starts both servers and opens the app at http://localhost:5173.

**By hand**, in two terminals:

```bash
cd backend && ..\venv\Scripts\python server.py      # API on http://127.0.0.1:8000
cd frontend && npm run dev                          # app on http://localhost:5173
```

**Terminal only:** `python main.py` for voice, or `python main.py --text` to type.

Gmail and Calendar need a one-time Google Cloud OAuth setup. See [backend/README.md](backend/README.md) for that, all `.env` settings and example voice commands.

### API

| What | Endpoint |
|---|---|
| Send a message, get the answer and tool results | `POST /api/chat` |
| Live progress (thinking, tool running, notifications) | `WS /ws` |
| Voice → text | `POST /api/transcribe` |
| Text → voice | `POST /api/tts` |
| Panels: to-dos, reminders, notes, sticky notes | `GET /api/todos` etc. |
| Code card: file text and HTML preview | `GET /api/code/file`, `/api/code/preview` |

### Tests

```bash
cd backend
..\venv\Scripts\python -m unittest discover -s tests
```

---

## Security & Privacy
- API keys, OAuth tokens, the browser profile and personal data are kept out of the repository by `.gitignore`.
- The server binds to `127.0.0.1` and accepts requests only from the local frontend.
- The agent never types passwords or payment details, never makes purchases and never applies for jobs on its own.

---

## Author

**Umer Farooq**: built during the AI Bootcamp at XpertDigi.
