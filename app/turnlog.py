"""Turn log row (SDS, Data design). Phase 1 writes one JSON line per turn to
the console; phase 2 writes the same row to Postgres. No message content is
stored and the user id is hashed."""

import hashlib
import json
import logging
import os
from datetime import datetime, timezone

from app.state import TurnState

logger = logging.getLogger("turnlog")


def hash_user(user_id: str) -> str:
    salt = os.environ.get("LOG_SALT", "")
    return hashlib.sha256((salt + user_id).encode()).hexdigest()[:16]


def build_row(state: TurnState, latency_ms: int) -> dict:
    return {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "user_hash": hash_user(state.user_id),
        "language": state.language,
        "language_source": state.language_source,
        "language_disagreement": state.language_disagreement,
        "intent": state.intent,
        "reason_code": state.out_of_scope_reason,
        "answered_by": state.answered_by,
        "exit_reason": state.exit_reason,
        "error": state.error,
        "kb_version": state.kb_version,
        "template_id": state.template_id,
        "sources": state.sources,
        "validator_result": state.validation.model_dump(),
        "guard_fallback": state.guard_fallback,
        "latency_ms": latency_ms,
        "models": state.models,
        "tokens_in": state.tokens_in,
        "tokens_out": state.tokens_out,
    }


def write_row(row: dict) -> None:
    logger.info(json.dumps(row, ensure_ascii=False))
