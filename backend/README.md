# 🎙️ Voice-Controlled AI Agent

A Python agent you talk to (or type to) that acts on your behalf: it browses
websites, plays YouTube, searches LinkedIn jobs and scores them against your
CV, manages Gmail and Google Calendar, sets reminders, keeps to-dos and notes,
summarises documents, translates, and briefs you every morning.

## Features

- 🗣️ **Wake word**: say “Hey Agent, …”. After each reply it keeps listening for 20 s, so the conversation flows naturally.
- ✋ **Barge-in**: start talking while the agent is speaking and it stops to listen.
- ⚡ **faster-whisper** speech recognition, running locally and 3–4× faster on CPU than the original Whisper.
- 🔊 **Neural voices** via Edge-TTS (free; includes Urdu), with optional ElevenLabs and an offline Windows voice as fallback.
- 🧠 **Native tool calling with multi-step tasks**, e.g. “find Python jobs in Lahore and add the first one to my to-dos”.
- 📧 **Gmail** (official API): inbox, read, search, compose with attachments, reply / reply-all, forward, labels, archive, star, trash, download attachments.
- 📅 **Google Calendar**: agenda, next event, create events (with invitations), delete events.
- ⏰ **Proactive**: reminders announced on time, a morning briefing, and job alerts for new LinkedIn postings.
- 📝 **Productivity**: to-dos, notes, PDF/Word summaries and Q&A, and translation (spoken in a native voice).
- 🧭 **Search notes by meaning** with ChromaDB: “search my notes for money” finds your budget note. It uses local embeddings, so no API key is needed. Try `python examples/chroma_demo.py` to see how the vectors work.
- 💼 **Job assistant**: scores LinkedIn jobs against your CV and writes tailored cover letters (.docx). It never auto-applies.
- 🌍 **Browser**: YouTube, LinkedIn, XpertDigi, Google, Amazon, eBay, Alibaba, and form filling.
- ✅ **Voice confirmation**: sending, submitting, inviting and deleting happen only after you say “yes”.

## Setup

```bash
cd voice-agent
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # then set LLM_PROVIDER and its API key
python main.py --text       # keyboard mode
python main.py              # voice mode
```

The first voice run downloads the speech model (about 150 MB for `base`).
Set `WHISPER_MODEL=small` if it mishears names; it's slower but more accurate.

### Google APIs (Gmail + Calendar), one-time setup

Without this setup, Gmail still works through the browser (list, read, search,
compose), but reply, forward, labels, attachments, Calendar, and the email part
of the briefing need the API.

1. Open <https://console.cloud.google.com/>, create a project, and enable the **Gmail API** and the **Google Calendar API**.
2. Under **OAuth consent screen**, choose *External*, then add your own Gmail address as a **Test user**.
3. Under **Credentials → Create credentials → OAuth client ID**, choose **Desktop app** and download the JSON file.
4. Save it as `config/google_credentials.json`.
5. Ask the agent “check my email”. A browser window opens once for you to allow access, and the token is saved to `config/google_token.json`.

> Test-mode apps get tokens that expire after 7 days. If Gmail stops working,
> delete `config/google_token.json` and sign in again.

### Optional

- **CV**: set `CV_PATH=C:\Users\you\Documents\CV.pdf` for job scoring and cover letters.
- **Contacts**: copy `config/contacts.example.json` to `config/contacts.json` so you can say “email Ali”.
- **Voice**: set `EDGE_VOICE` (e.g. `en-GB-SoniaNeural`, `en-IN-NeerjaNeural`), or use `TTS_ENGINE=elevenlabs` with an API key.
- **Briefing**: `BRIEFING_TIME=09:00`. If you start the agent within 4 hours after that time, you get that day's briefing once.

## What you can say

| Area | Examples |
|---|---|
| **Wake / sleep** | “Hey Agent, what's on my calendar today?” · “Hey Agent” → “Yes?” → … · “Go to sleep” |
| **YouTube** | “Play Atif Aslam songs” · “Search YouTube for Python tutorials” · “Play video 2” · “Pause” · “Next” · “Volume up” |
| **LinkedIn** | “Find remote React jobs posted this week” · “Open job 3” · “Search people named Ali Khan” |
| **Job assistant** | “Score these jobs against my CV” · “Write a cover letter for job 1” · “Alert me about new Django jobs in Lahore” · “List my job alerts” |
| **Gmail** | “Check my unread emails” · “Read email 2” · “Reply saying I'll join at 3” · “Forward it to sara@x.com” · “Archive it” · “Label it Invoices” · “Download its attachments” · “Email Ali the report.pdf with a short summary” → “Yes, send it” |
| **Calendar** | “What's on tomorrow?” · “Schedule a call with ali@x.com Friday 3 pm for 30 minutes” → “Yes” · “Delete event 2” |
| **Reminders / to-dos / notes** | “Remind me in 20 minutes to stretch” · “Remind me every weekday at 9 to check email” · “Add buy groceries to my to-dos” · “Take a note: …” · “Search my notes about money” (finds notes by meaning) |
| **Memory** | “Your name is Merry” → “What's your name?” (remembered after restarts) · “Remember my manager is Sara” · “Who is my boss?” · “Forget that” |
| **Documents** | “Summarise contract.pdf” · “What's the deadline in proposal.docx?” |
| **Translate** | “Translate ‘thank you for your help’ into Urdu” (spoken in an Urdu voice) |
| **Briefing** | “Give me my briefing” (and automatically each morning) |
| **XpertDigi** | “Show XpertDigi's SEO services” · “Latest XpertDigi blog posts” · “Fill the XpertDigi contact form …” → “Yes” |
| **Shopping / web** | “Search running shoes on eBay” · “Open result 2” · “What's the weather in Lahore?” |
| **Multi-step** | “Find Python jobs in Lahore and email me the top 3” · “Summarise report.pdf and save it as a note” |

### Safety

- Sending, replying, forwarding, form submission, calendar invitations, and deleting are prepared first and run only after **your** “yes”. That check happens before the AI model is called, so neither the model nor text in a web page or email can trigger them.
- It never types passwords or payment details, never buys anything, and never applies to jobs, posts or sends messages on LinkedIn.
- Browser logins live in a separate Chrome profile (`browser_profile/`). You sign in by hand once.

### Tips

- **Headphones** make barge-in reliable, and stop the mic from hearing YouTube.
  On speakers, raise `BARGE_IN_THRESHOLD` (e.g. `0.08`) if the agent interrupts itself.
- **Groq free tier** allows 8,000 tokens/min. `TOOL_SELECTION=auto` (the default)
  sends only the tools each request needs, which keeps responses fast. If you
  still hit limits, wait a minute or switch to `LLM_PROVIDER=openai`.
- **Job alerts** are checked while the agent is running, in its Chrome window.

## Project Structure

```
voice-agent/
├── main.py                  # Voice/text loop: wake word, barge-in, notifications
├── config/settings.py       # Environment + constants
├── speech/
│   ├── listener.py          # Microphone + faster-whisper / Whisper STT
│   ├── speaker.py           # Neural TTS, multilingual voices, barge-in
│   ├── wake.py              # Wake-phrase detection
│   └── mic.py               # Microphone selection
├── agent/
│   ├── brain.py             # Native tool-calling loop (multi-step)
│   ├── tools.py             # Tool schemas + per-request tool selection
│   ├── proactive.py         # Reminders, morning briefing, job-alert scheduler
│   ├── memory.py            # Conversation history
│   └── llm_client.py        # OpenAI / Groq client
├── actions/
│   ├── registry.py          # Tool name → handler
│   ├── confirmation.py      # "Yes, send it" confirmations
│   ├── browser_session.py   # Shared Chrome (persistent profile, tab per site)
│   ├── browser_actions.py   # Google/Amazon/eBay/Alibaba, forms
│   ├── youtube_actions.py   # Search, play, playback controls
│   ├── linkedin_actions.py  # Jobs, job details, people
│   ├── jobs_assistant.py    # CV scoring, cover letters, job alerts
│   ├── gmail_actions.py     # Gmail (API, or browser fallback)
│   ├── gmail_api.py         # Gmail API wrapper
│   ├── calendar_actions.py  # Google Calendar
│   ├── google_auth.py       # OAuth for Google APIs
│   ├── productivity.py      # Reminders, to-dos, notes
│   ├── documents.py         # PDF / Word / text reading + condensing
│   ├── translate_actions.py # Translation + native-voice speech
│   ├── xpertdigi_actions.py # XpertDigi website
│   └── file/web/system_actions.py
├── utils/vector_store.py    # ChromaDB index: search notes by meaning
├── examples/chroma_demo.py  # Learn how embeddings + vector search work
├── data/                    # Your reminders, to-dos, notes, alerts (git-ignored)
│   └── chroma/              # ChromaDB vector index (rebuilt from notes if deleted)
└── output/                  # Cover letters, attachments (git-ignored)
```

## Requirements

- Python 3.10+ (tested on 3.14), Windows 10/11, Google Chrome, a microphone
- OpenAI or Groq API key (matching `LLM_PROVIDER`)
- Internet access for Edge voices; without it, the offline Windows voice is used
