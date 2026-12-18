"""core(text, history, language, kb): the channel-agnostic pipeline.

Fixed stage order, built as a LangGraph graph:

    preflight ─┬─> (exit: escalated / duplicate / empty) ─> END
               └─> language_resolve ─> understand ─┬─> handoff ──┐
                                                   ├─> template ─┼─> guard ─> END
                                                   └─> generate ─┘     │
                                                         ^─────────────┘ (failed draft, once)

No stage chooses its own successor. The only branch on content is after
understand, and it branches on intent (app.intents.route_on_intent), never on
language. The only loop is guard -> generate, taken at most once. The channel adapter, not core, knows which platform a message came
from.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from time import perf_counter

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from app import generate as generate_mod
from app import guard as guard_mod
from app import respond as respond_mod
from app import understand as understand_mod
from app.intents import route_on_intent
from app.kb import KnowledgeBase, agency_name
from app.language import STICKY_MIN_WORDS, clear_language, has_urdu_script, word_count
from app.state import MAX_HISTORY_TURNS, Channel, Language, Turn, TurnState
from app.trace import write_trace
from app.turnlog import build_row, write_row
from app.generate import Generator
from app.understand import Understander


@dataclass
class Context:
    """Per-call dependencies that are not part of the turn's state."""

    kb: KnowledgeBase
    seen_message_ids: set[str] | None = None  # owned by the adapter / session
    understander: Understander | None = None  # None = the configured model
    generator: Generator | None = None  # None = the configured model
    agency_name: str = "the agency"


# --- stages owned by core --------------------------------------------------


def preflight(state: TurnState, runtime: Runtime[Context]) -> dict:
    """No model call. Escalation, dedup and empty input exit early."""
    update = {"kb_version": runtime.context.kb.version}
    if state.escalated:
        return update | {"exit_reason": "escalated"}
    seen = runtime.context.seen_message_ids
    if state.message_id is not None and seen is not None:
        if state.message_id in seen:
            return update | {"exit_reason": "duplicate"}
        seen.add(state.message_id)
    if not state.text.strip():
        return update | {"exit_reason": "empty"}
    return update


def language_resolve(state: TurnState) -> dict:
    """Session language wins, unless the customer writes a full message (4+
    words) that is clearly the other language: then the thread switches.
    Short replies ("ok", "theek hai") never switch it. Urdu script input is
    answered in Roman Urdu. Otherwise the decision is deferred to understand."""
    if state.language is not None:
        clear = clear_language(state.text)
        if clear and clear != state.language and word_count(state.text) >= STICKY_MIN_WORDS:
            return {"language": clear, "language_source": "detected", "language_sticky": True}
        return {"language_source": state.language_source or "session"}
    if has_urdu_script(state.text):
        return {
            "language": "ur-roman",
            "language_source": "detected",
            "language_sticky": word_count(state.text) >= STICKY_MIN_WORDS,
        }
    return {}


def _after_preflight(state: TurnState) -> str:
    return END if state.exit_reason else "language_resolve"


def _after_understand(state: TurnState) -> str:
    return route_on_intent(state.intent, state.out_of_scope_reason, state.error, state.field)


# --- graph -----------------------------------------------------------------


def build_graph(overrides: dict[str, Callable] | None = None):
    """Compile the pipeline. `overrides` replaces named stage functions, for
    tests only."""
    nodes: dict[str, Callable] = {
        "preflight": preflight,
        "language_resolve": language_resolve,
        "understand": understand_mod.understand,
        "handoff": respond_mod.handoff,
        "template": respond_mod.template,
        "generate": generate_mod.generate,
        "guard": guard_mod.guard,
    }
    nodes.update(overrides or {})

    g = StateGraph(TurnState, context_schema=Context)
    for name, fn in nodes.items():
        g.add_node(name, fn)

    g.add_edge(START, "preflight")
    g.add_conditional_edges("preflight", _after_preflight, ["language_resolve", END])
    g.add_edge("language_resolve", "understand")
    g.add_conditional_edges("understand", _after_understand, ["handoff", "template", "generate"])
    for dest in ("handoff", "template", "generate"):
        g.add_edge(dest, "guard")
    # The one loop: a generated draft that fails the guard is regenerated
    # once; the guard itself substitutes T8 if the second draft fails too.
    g.add_conditional_edges("guard", guard_mod.after_guard, {"generate": "generate", "end": END})
    return g.compile()


_GRAPH = build_graph()


def core(
    text: str,
    history: Iterable[Turn | dict],
    language: Language | None,
    kb: KnowledgeBase,
    *,
    user_id: str = "anonymous",
    message_id: str | None = None,
    channel: Channel = "web",
    escalated: bool = False,
    seen_message_ids: set[str] | None = None,
    understander: Understander | None = None,
    generator: Generator | None = None,
    graph=None,
) -> TurnState:
    """Run one turn. Returns the final state; `state.reply` is None when the
    turn exits early and nothing should be sent."""
    started = perf_counter()
    turns = [t if isinstance(t, Turn) else Turn(**t) for t in history]
    initial = TurnState(
        text=text,
        user_id=user_id,
        message_id=message_id,
        channel=channel,
        history=turns[-MAX_HISTORY_TURNS:],
        escalated=escalated,
        language=language,
        language_source="session" if language else None,
    )
    ctx = Context(
        kb=kb,
        seen_message_ids=seen_message_ids,
        understander=understander,
        generator=generator,
        agency_name=agency_name(kb),
    )
    result = (graph or _GRAPH).invoke(initial, context=ctx)
    state = TurnState(**result)
    latency_ms = round((perf_counter() - started) * 1000)
    write_row(build_row(state, latency_ms=latency_ms))  # content-free (SDS)
    write_trace(state, latency_ms)  # full development trace (logs/traces.jsonl)
    return state
