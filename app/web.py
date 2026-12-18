"""Demo web adapter (task 1.8).

A browser chat in front of core(). The adapter owns what core does not:
sessions (history, sticky language, seen message ids) and rendering. The
model API key stays on this server; the page only ever talks to /api/*.

Run:  uv run uvicorn app.web:app --reload     then open http://127.0.0.1:8000

Sessions live in memory and vanish on restart. Phase 2 moves them to Redis
with a 48 h TTL (task 2.4).
"""

import logging
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core import core
from app.kb import KnowledgeBase, load_kb
from app.state import MAX_HISTORY_TURNS, Language, Turn
from app.templates import content

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

STATIC = Path(__file__).parent / "static"
MAX_SESSIONS = 1000
MAX_TEXT_CHARS = 1000  # WhatsApp allows more; a demo enquiry never needs it

# Test hooks: None means the configured models (app.llm).
UNDERSTANDER = None
GENERATOR = None


@dataclass
class Session:
    history: list[Turn] = field(default_factory=list)
    language: Language | None = None
    seen_message_ids: set[str] = field(default_factory=set)
    lock: threading.Lock = field(default_factory=threading.Lock)


class Store:
    """In-memory sessions, least recently used dropped beyond MAX_SESSIONS."""

    def __init__(self) -> None:
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sid: str) -> Session:
        with self._lock:
            s = self._sessions.pop(sid, None) or Session()
            self._sessions[sid] = s
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
            return s

    def drop(self, sid: str) -> None:
        with self._lock:
            self._sessions.pop(sid, None)


class KBHolder:
    kb: KnowledgeBase | None = None


KB = KBHolder()
SESSIONS = Store()
_kb_lock = threading.Lock()


def get_kb() -> KnowledgeBase:
    """Load and validate the KB once. Called at startup, and again on first
    use in case the host (e.g. a serverless platform) skips startup hooks."""
    if KB.kb is None:
        with _kb_lock:
            if KB.kb is None:
                kb = load_kb()
                content(kb)  # a bad template or fact fails here, not mid-conversation
                KB.kb = kb
                log.info("knowledge base %s loaded (%d docs%s)", kb.version, len(kb.docs),
                         ", DUMMY DATA" if kb.is_dummy else "")
    return KB.kb


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_kb()  # fail at startup, not on the first customer, if the KB is bad
    yield


app = FastAPI(title="Umrah enquiry demo", lifespan=lifespan)


class ChatIn(BaseModel):
    session_id: str = Field(min_length=8, max_length=64)
    message_id: str | None = Field(default=None, max_length=64)
    text: str = Field(max_length=MAX_TEXT_CHARS)


@app.get("/")
def index():
    # No caching: a demo page edit must show on the next load.
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/info")
def info():
    from app.facts import office

    kb = get_kb()
    return {"agency": office(kb).agency_name, "kb_version": kb.version, "dummy": kb.is_dummy}


@app.post("/api/chat")
def chat(body: ChatIn):
    try:
        kb = get_kb()
    except Exception as e:
        log.error("knowledge base failed to load: %s: %s", type(e).__name__, e)
        raise HTTPException(503, "knowledge base not loaded")
    session = SESSIONS.get(body.session_id)
    with session.lock:  # one turn at a time per conversation
        started = time.perf_counter()
        state = core(
            body.text,
            session.history,
            session.language,
            kb,
            user_id=body.session_id,
            message_id=body.message_id or str(uuid.uuid4()),
            channel="web",
            seen_message_ids=session.seen_message_ids,
            understander=UNDERSTANDER,
            generator=GENERATOR,
        )
        if state.reply is not None:
            session.history = (session.history + [
                Turn(role="user", text=body.text),
                Turn(role="bot", text=state.reply.text),
            ])[-MAX_HISTORY_TURNS:]
        # Store the language only when the turn was long enough to trust or
        # was an explicit switch, so "ok" never flips the thread.
        if state.language_sticky or state.language_source == "override":
            session.language = state.language

        return {
            "reply": state.reply.model_dump() if state.reply else None,
            "language": session.language,
            "debug": {
                "intent": state.intent,
                "reason_code": state.out_of_scope_reason,
                "answered_by": state.answered_by,
                "template_id": state.template_id,
                "language": state.language,
                "language_source": state.language_source,
                "sources": state.sources,
                "validation": state.validation.model_dump(),
                "guard_fallback": state.guard_fallback,
                "error": state.error,
                "exit_reason": state.exit_reason,
                "tokens": [state.tokens_in, state.tokens_out],
                "models": state.models,
                "latency_ms": round((time.perf_counter() - started) * 1000),
            },
        }


@app.post("/api/reset")
def reset(body: dict):
    sid = str(body.get("session_id", ""))
    SESSIONS.drop(sid)
    return {"ok": True}
