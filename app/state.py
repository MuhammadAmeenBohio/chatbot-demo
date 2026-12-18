"""The per-turn state object (SDS, Data design). Created per turn, discarded
after the log row is written."""

from typing import Literal

from pydantic import BaseModel, Field

from app.intents import ReasonCode

Language = Literal["en", "ur-roman"]
LanguageSource = Literal["session", "detected", "button", "override"]
Channel = Literal["web", "whatsapp"]
AnsweredBy = Literal["handoff", "template", "generation"]

MAX_HISTORY_TURNS = 8


class Turn(BaseModel):
    role: Literal["user", "bot"]
    text: str


class Block(BaseModel):
    """A non-text part of the reply. Rendered natively on WhatsApp, previewed
    as a card in the web demo."""

    kind: Literal["list", "buttons", "location", "contact"]
    data: dict = Field(default_factory=dict)


class Reply(BaseModel):
    text: str
    blocks: list[Block] = Field(default_factory=list)


class Validation(BaseModel):
    """Guard results for the reply that was checked last. None means the check
    has not run (e.g. the turn exited in preflight)."""

    numbers_ok: bool | None = None
    banned_words_ok: bool | None = None
    script_ok: bool | None = None
    language_match: bool | None = None
    single_message_ok: bool | None = None
    attempts: int = 0  # generated drafts checked this turn (max 2)


class TurnState(BaseModel):
    # Input
    text: str
    user_id: str = "anonymous"
    message_id: str | None = None
    channel: Channel = "web"
    history: list[Turn] = Field(default_factory=list)
    escalated: bool = False

    # Language: a field threaded through every stage, never a branch.
    language: Language | None = None
    language_source: LanguageSource | None = None

    # Set when the adapter should store `language` on the session: the
    # message was long enough to call (4+ words) or was an explicit switch.
    language_sticky: bool = False
    # The function-word cross-check disagreed with the model: worth reviewing.
    language_disagreement: bool = False

    # Understand output
    intent: str | None = None
    package_ids: list[str] = Field(default_factory=list)  # 0, 1, or 2 for compare
    field: str | None = None
    budget_text: str | None = None  # as the customer wrote it, e.g. "sawa teen lakh"
    budget_pkr: int | None = None  # parsed from budget_text by task 1.4
    out_of_scope_reason: ReasonCode | None = None
    error: str | None = None  # a stage failed; the turn degrades to the office handoff

    # Respond / guard output
    exit_reason: Literal["escalated", "duplicate", "empty"] | None = None
    answered_by: AnsweredBy | None = None
    template_id: str | None = None
    reply: Reply | None = None
    sources: list[str] = Field(default_factory=list)  # doc ids a generated reply cites
    validation: Validation = Field(default_factory=Validation)
    # Why the guard rejected the last generated draft; set only while a
    # regeneration is pending. Holds check names and numbers, no customer text.
    guard_feedback: str | None = None
    # The generated reply failed twice and was replaced by T8.
    guard_fallback: bool = False

    # Development trace: one entry per stage that did something (model calls
    # with their full output and reasoning, guard decisions). Written to the
    # trace file (app.trace), never to the content-free turn log.
    trace: list[dict] = Field(default_factory=list)

    # Accounting
    models: list[str] = Field(default_factory=list)  # "understand=groq:openai/gpt-oss-120b", ...
    kb_version: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
