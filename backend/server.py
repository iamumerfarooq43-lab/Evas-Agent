"""
backend/server.py

Web API for the React frontend. Runs the same Brain and tools as main.py.

    python server.py            → http://127.0.0.1:8000  (API + built frontend)

Endpoints
    GET  /api/status            assistant name, models, voice
    POST /api/chat              {"text"} → answer, tool calls, pending confirmation
    POST /api/reset             new conversation
    POST /api/transcribe        WAV audio body → {"text"}
    POST /api/tts               {"text", "language"} → MP3
    GET  /api/todos | /api/reminders | /api/notes | /api/sticky-notes
    POST /api/sticky-notes {text}  ·  DELETE /api/sticky-notes/{id}
    POST /api/todos/{id}/toggle
    GET/POST/DELETE /api/cv     active resume for the Jobs panel (upload: raw body + X-Filename)
    POST /api/jobs/search       Jobs panel: search LinkedIn / Indeed / Rozee.pk + score against the resume
    GET  /api/code/file?path=   code file text (only inside CODE_ROOTS)
    GET  /api/code/preview?path= HTML file for the sandboxed preview
    WS   /ws                    live events: thinking, tool_start, tool_end, notification

Safety: binds to 127.0.0.1 only, allows requests only from the local frontend
(CORS + WebSocket origin check), and POST bodies must be JSON/WAV, so other
websites can't drive the agent from your browser.

Every agent request runs on ONE dedicated thread: the browser tools
(Playwright sync API) only work from the thread that started them.
"""

import asyncio
import io
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
import soundfile as sf
import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import settings
from utils import storage, vector_store
from utils.logger import logger

HOST, PORT = "127.0.0.1", 8000
ALLOWED_ORIGINS = [
    "http://localhost:5173", "http://127.0.0.1:5173",
    f"http://localhost:{PORT}", f"http://{HOST}:{PORT}",
]
FRONTEND_DIST = settings.ROOT_DIR.parent / "frontend" / "dist"

_agent_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent")
_speech_thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix="speech")
_brain = None
_loop: asyncio.AbstractEventLoop | None = None
_sockets: set[WebSocket] = set()


# ── Live events over WebSocket ────────────────────────────────────────────────

async def _broadcast(message: dict) -> None:
    data = json.dumps(message, default=str)
    for ws in list(_sockets):
        try:
            await ws.send_text(data)
        except Exception:
            _sockets.discard(ws)


def _emit_threadsafe(message: dict) -> None:
    """Called from the agent/proactive threads."""
    if _loop is not None:
        asyncio.run_coroutine_threadsafe(_broadcast(message), _loop)


def _on_brain_event(kind: str, data: dict) -> None:
    _emit_threadsafe({"type": kind, **data})


def _get_brain():
    """Create the Brain on the agent thread (lazy)."""
    global _brain
    if _brain is None:
        from agent.brain import Brain

        _brain = Brain()
        _brain.on_event = _on_brain_event
    return _brain


async def _in_agent(fn, *args):
    return await asyncio.get_running_loop().run_in_executor(_agent_thread, fn, *args)


async def _job_alert_loop() -> None:
    """Browser-based job alerts must run on the agent thread too."""
    from agent import proactive

    while True:
        await asyncio.sleep(30)
        if proactive.job_check_requested.is_set():
            for message in await _in_agent(proactive.run_pending_job_checks):
                await _broadcast({"type": "notification", "text": message})


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _loop
    _loop = asyncio.get_running_loop()
    from agent import proactive

    proactive.start(lambda text: _emit_threadsafe({"type": "notification", "text": text}))
    await _in_agent(_get_brain)
    jobs = asyncio.create_task(_job_alert_loop())
    # Load the speech model in the background so the first mic use is fast.
    _loop.run_in_executor(_speech_thread, _prepare_speech)
    logger.info(f"[server] Ready on http://{HOST}:{PORT}")
    yield
    jobs.cancel()
    proactive.stop()


def _prepare_speech() -> None:
    try:
        from speech.listener import prepare_listener

        prepare_listener()
    except Exception as exc:
        logger.warning(f"[server] Speech model not loaded: {exc}")


app = FastAPI(title="Voice Agent API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-Filename"],
)

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def block_cross_site_writes(request: Request, call_next):
    """
    CSRF guard: browsers attach an Origin header to POST/DELETE requests. Refuse
    any that come from another website (or a sandboxed page, Origin "null"),
    so a site you visit can't reset the chat or change your data. Requests
    without an Origin (curl, tests, the Python CLI) are local and allowed.
    """
    origin = request.headers.get("origin")
    if (request.method in _UNSAFE_METHODS and request.url.path.startswith("/api/")
            and origin is not None and origin not in ALLOWED_ORIGINS):
        logger.warning(f"[server] Blocked cross-site {request.method} {request.url.path} from {origin}")
        return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
    return await call_next(request)


# ── Chat ──────────────────────────────────────────────────────────────────────

class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _chat(text: str) -> dict:
    from actions import confirmation

    brain = _get_brain()
    answer = brain.process(text)
    return {
        "answer": answer,
        "speech": brain.last_speech,
        "speech_extra": [{"text": t, "language": lang} for t, lang in brain.last_speech_extra],
        "tools": brain.last_tool_calls,
        "pending": confirmation.has_pending(),
        "pending_prompt": confirmation.pending_prompt(),
    }


@app.post("/api/chat")
async def chat(body: ChatIn) -> dict:
    return await _in_agent(_chat, body.text.strip())


@app.post("/api/reset")
async def reset() -> dict:
    await _in_agent(lambda: _get_brain().reset())
    return {"ok": True}


@app.get("/api/status")
async def status() -> dict:
    from agent.tools import TOOLS

    return {
        "assistant_name": vector_store.get_agent_name() or "Assistant",
        "user_name": settings.ASSISTANT_NAME,
        "llm": f"{settings.LLM_PROVIDER} · {settings.LLM_MODEL}",
        "model": settings.LLM_MODEL,
        "stt": f"{settings.STT_ENGINE} · {settings.WHISPER_MODEL}",
        "tts": settings.TTS_ENGINE,
        "wake_words": settings.WAKE_WORDS,
        "tools": len(TOOLS),
    }


# ── Voice ─────────────────────────────────────────────────────────────────────

def _transcribe(data: bytes) -> str:
    from speech.listener import transcribe

    audio, rate = sf.read(io.BytesIO(data), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return transcribe(np.asarray(audio, dtype=np.float32), rate)


@app.post("/api/transcribe")
async def transcribe_audio(request: Request) -> dict:
    if not request.headers.get("content-type", "").startswith("audio/wav"):
        raise HTTPException(415, "Send WAV audio (Content-Type: audio/wav).")
    data = await request.body()
    if not data or len(data) > 20_000_000:
        raise HTTPException(400, "Audio is empty or too long.")
    text = await asyncio.get_running_loop().run_in_executor(_speech_thread, _transcribe, data)
    return {"text": text}


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: str = "en"


@app.post("/api/tts")
async def tts(body: TtsIn) -> Response:
    from speech.speaker import synthesize

    try:
        audio = await asyncio.get_running_loop().run_in_executor(
            _speech_thread, synthesize, body.text, body.language
        )
    except Exception as exc:
        logger.warning(f"[server] TTS failed: {exc}")
        raise HTTPException(503, "Text-to-speech is unavailable.")
    if not audio:
        return Response(status_code=204)
    return Response(audio, media_type="audio/mpeg")


# ── Side panels (read directly from storage) ──────────────────────────────────

@app.get("/api/todos")
async def todos() -> list[dict]:
    return storage.load_json("todos.json", [])


@app.post("/api/todos/{todo_id}/toggle")
async def toggle_todo(todo_id: int) -> dict:
    def mutate(items: list[dict]):
        for item in items:
            if int(item.get("id", 0)) == todo_id:
                item["done"] = not item.get("done", False)
                return item
        return None

    item = storage.update_json("todos.json", [], mutate)
    if item is None:
        raise HTTPException(404, "To-do not found.")
    return item


@app.get("/api/reminders")
async def reminders() -> list[dict]:
    return sorted(storage.load_json("reminders.json", []), key=lambda r: r.get("when", ""))


@app.get("/api/notes")
async def notes() -> list[dict]:
    folder = settings.DATA_DIR / "notes"
    out = []
    for path in sorted(folder.glob("*.md"), reverse=True)[:50] if folder.exists() else []:
        lines = path.read_text(encoding="utf-8").splitlines()
        out.append({
            "id": path.stem,
            "title": (lines[0].lstrip("# ") if lines else path.stem),
            "text": "\n".join(lines[2:])[:300],
            "date": path.name[:10],
        })
    return out


@app.get("/api/sticky-notes")
async def sticky_notes() -> list[dict]:
    from actions import sticky_notes as sn

    try:
        return [{"id": n["id"], "text": n["text"][:400]} for n in sn.load_notes()[:30]]
    except Exception as exc:
        logger.debug(f"[server] Sticky notes unavailable: {exc}")
        return []


class StickyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/api/sticky-notes")
async def add_sticky_note(body: StickyIn) -> dict:
    import sqlite3
    from actions import sticky_notes as sn

    try:
        return await asyncio.to_thread(sn.add_note, body.text)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except sqlite3.Error as exc:
        logger.warning(f"[server] Couldn't add sticky note: {exc}")
        raise HTTPException(500, f"Couldn't save the sticky note ({exc}).")


@app.delete("/api/sticky-notes/{note_id}")
async def delete_sticky_note(note_id: str) -> dict:
    import sqlite3
    from actions import sticky_notes as sn

    try:
        found = await asyncio.to_thread(sn.delete_note, note_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except sqlite3.Error as exc:
        logger.warning(f"[server] Couldn't delete sticky note: {exc}")
        raise HTTPException(500, f"Couldn't delete the sticky note ({exc}).")
    if not found:
        raise HTTPException(404, "Sticky note not found.")
    return {"ok": True}


# ── Resume (Jobs panel drag & drop) ───────────────────────────────────────────

@app.get("/api/cv")
async def get_cv() -> dict:
    from actions import cv_store

    profile = cv_store.get()
    if profile and not profile.get("roles"):          # an earlier detection failed: try again
        profile = await asyncio.get_running_loop().run_in_executor(None, cv_store.redetect)
    return {"profile": profile}


class JobSearchIn(BaseModel):
    keywords: str = Field(min_length=1, max_length=120)
    locations: list[str] = Field(default_factory=list, max_length=4)
    experience: list[str] = Field(default_factory=list, max_length=6)
    work_type: list[str] = Field(default_factory=list, max_length=3)
    posted_within: str = ""
    platforms: list[str] = Field(default_factory=lambda: ["linkedin"], max_length=3)
    count: int = Field(default=6, ge=1, le=10)


def _job_answer(output: str) -> str:
    """Short spoken summary of the scored list."""
    import re

    top = re.search(r"^1\. (\d+)% — (.+?) — ", output, flags=re.M)
    if not top:
        return output.splitlines()[0] if output else "I couldn't find jobs."
    found = len(re.findall(r"^\d+\. \d+% — ", output, flags=re.M))
    return f"I found {found} jobs. The best match is {top.group(2)} at {top.group(1)} percent. The full list is on your screen."


def _jobs_search(body: JobSearchIn, user_text: str) -> dict:
    """Run the job scorer directly (no chat-model round trip), then record it in the chat memory."""
    from actions import job_sites
    from actions.registry import execute_tool

    brain = _get_brain()
    args = {
        "action": "score", "keywords": body.keywords.strip(), "count": body.count,
        "locations": [l.strip() for l in body.locations if l.strip()],
        "experience": [e.lower() for e in body.experience],
        "work_type": [w.lower() for w in body.work_type],
        "posted_within": body.posted_within.lower(),
        "platforms": job_sites.normalize_platforms(body.platforms) or job_sites.DEFAULT_PLATFORMS,
    }
    _on_brain_event("tool_start", {"name": "jobs_assistant", "args": args})
    output = execute_tool("jobs_assistant", args)
    _on_brain_event("tool_end", {"name": "jobs_assistant", "args": args, "output": output[:2000]})
    answer = _job_answer(output)
    calls = [{"name": "jobs_assistant", "args": args, "output": output}]
    brain.record(user_text, answer, calls)
    return {"answer": answer, "speech": answer, "speech_extra": [], "tools": calls, "pending": False, "pending_prompt": ""}


@app.post("/api/jobs/search")
async def jobs_search(body: JobSearchIn) -> dict:
    from actions import job_sites

    where = ", ".join(body.locations) or "anywhere"
    sites = [job_sites.PLATFORMS[p] for p in job_sites.normalize_platforms(body.platforms)] or ["LinkedIn"]
    on = sites[0] if len(sites) == 1 else ", ".join(sites[:-1]) + " and " + sites[-1]
    user_text = f"Find {body.keywords} jobs in {where} on {on} and score them against my resume."
    return await _in_agent(_jobs_search, body, user_text)


@app.post("/api/cv")
async def upload_cv(request: Request) -> dict:
    from actions import cv_store

    # A custom header makes browsers send a CORS preflight, so only our frontend can upload.
    from urllib.parse import unquote

    filename = unquote(request.headers.get("x-filename", ""))
    if not filename:
        raise HTTPException(400, "Missing X-Filename header.")
    data = await request.body()
    try:
        profile = await asyncio.get_running_loop().run_in_executor(None, cv_store.save, filename, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return {"profile": profile}


@app.delete("/api/cv")
async def delete_cv() -> dict:
    from actions import cv_store

    return {"removed": cv_store.remove()}


# ── Code files (for the code card) ────────────────────────────────────────────

def _code_path(raw: str) -> Path:
    from actions import code_actions
    from actions.file_actions import resolve_path

    path = resolve_path(raw, code_actions.default_base())
    if path is None or (error := code_actions.check_path(path)) or not path.is_file():
        raise HTTPException(404, error if path is not None and error else "File not found.")
    return path


@app.get("/api/code/file")
async def code_file(path: str) -> dict:
    file = _code_path(path)
    if file.stat().st_size > 300_000:
        raise HTTPException(413, "File too large to show.")
    return {"path": str(file), "name": file.name, "content": file.read_text(encoding="utf-8", errors="replace")}


@app.get("/api/code/preview")
async def code_preview(path: str) -> HTMLResponse:
    file = _code_path(path)
    if file.suffix.lower() not in {".html", ".htm"}:
        raise HTTPException(415, "Only HTML files can be previewed.")
    # The frontend shows this in a sandboxed iframe (scripts, no same-origin).
    return HTMLResponse(file.read_text(encoding="utf-8", errors="replace"),
                        headers={"Content-Security-Policy": "sandbox allow-scripts allow-modals"})


# ── WebSocket ─────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket(ws: WebSocket) -> None:
    origin = ws.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        await ws.close(code=1008)
        return
    await ws.accept()
    _sockets.add(ws)
    try:
        while True:
            await ws.receive_text()      # keep-alive pings from the client
    except WebSocketDisconnect:
        pass
    finally:
        _sockets.discard(ws)


# ── Built frontend (npm run build) ────────────────────────────────────────────

if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{_path:path}", include_in_schema=False)
    async def spa(_path: str) -> FileResponse:
        return FileResponse(FRONTEND_DIST / "index.html")


def _port_free(host: str, port: int) -> bool:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
            return True
        except OSError:
            return False


if __name__ == "__main__":
    # Check first, so we don't load the agent and speech model just to fail.
    if not _port_free(HOST, PORT):
        print(
            f"\n  Port {PORT} is already in use: the agent server is probably already running.\n"
            f"  • Open http://{HOST}:{PORT} (or http://localhost:5173 with npm run dev), or\n"
            f"  • close the other server window / press Ctrl+C in it, then run this again.\n"
        )
        raise SystemExit(1)
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")
