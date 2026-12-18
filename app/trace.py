"""Development trace: one JSON line per turn in logs/traces.jsonl.

Unlike the turn log (app.turnlog, content-free per the SDS), the trace holds
everything needed to see why the bot answered as it did: the customer's
message, the language decision, each model call with its full output and
reasoning (when the provider returns it), the route, every guard check and
the reply that was sent.

It contains customer messages, so it is for development and the demo only:
git-ignored, and switched off with TRACE_FILE= (empty) in .env. Do not run
it on the live WhatsApp number without a retention and consent decision.

Read it with e.g.:  Get-Content logs\\traces.jsonl -Tail 1 | python -m json.tool
"""

import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from app.state import TurnState
from app.turnlog import hash_user

DEFAULT_TRACE_FILE = Path(__file__).resolve().parent.parent / "logs" / "traces.jsonl"
_lock = threading.Lock()
log = logging.getLogger(__name__)


def trace_path() -> Path | None:
    value = os.environ.get("TRACE_FILE")
    if value is None:
        # Serverless hosts (Vercel) allow writes only under /tmp, and wipe it
        # when the instance stops: traces there are short-lived.
        return Path("/tmp/traces.jsonl") if os.environ.get("VERCEL") else DEFAULT_TRACE_FILE
    return Path(value) if value.strip() else None


def build_trace(state: TurnState, latency_ms: int) -> dict:
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "user_hash": hash_user(state.user_id),
        "message_id": state.message_id,
        "channel": state.channel,
        "kb_version": state.kb_version,
        "input": {
            "text": state.text,
            "history_turns": len(state.history),
            "session_language": state.language if state.language_source == "session" else None,
        },
        "language": {
            "result": state.language,
            "source": state.language_source,
            "sticky": state.language_sticky,
            "disagreement": state.language_disagreement,
        },
        "route": {
            "intent": state.intent,
            "reason_code": state.out_of_scope_reason,
            "package_ids": state.package_ids,
            "field": state.field,
            "budget_text": state.budget_text,
            "budget_pkr": state.budget_pkr,
            "answered_by": state.answered_by,
            "template_id": state.template_id,
            "exit_reason": state.exit_reason,
        },
        "steps": state.trace,
        "reply": state.reply.model_dump() if state.reply else None,
        "sources": state.sources,
        "validation": state.validation.model_dump(),
        "guard_fallback": state.guard_fallback,
        "error": state.error,
        "models": state.models,
        "tokens": {"in": state.tokens_in, "out": state.tokens_out},
        "latency_ms": latency_ms,
    }


def write_trace(state: TurnState, latency_ms: int) -> None:
    path = trace_path()
    if path is None:
        return
    try:
        line = json.dumps(build_trace(state, latency_ms), ensure_ascii=False)
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception as e:
        # A trace problem (read-only disk, full disk) must never break a reply.
        log.warning("trace not written to %s: %s: %s", path, type(e).__name__, e)
