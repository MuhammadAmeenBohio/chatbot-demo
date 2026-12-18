"""Respond stage: handoff and template, two of the three destinations of the
single branch (the third, generation, is app.generate).

Both are deterministic: authored text from file 08 with slots filled from
documents 01 and 07 (app.templates).

A template that cannot be rendered degrades to the office handoff (T7), which
is always correct.
"""

import logging

from langgraph.runtime import Runtime

from app.intents import HANDOFF_TEMPLATE
from app.state import Block, Language, Reply, TurnState
from app.templates import (
    Content, best_fit, compare_slots, content, office_slots, package_slots, price, render,
)

log = logging.getLogger(__name__)

# Last resort when even the KB cannot be read: no numbers, so nothing to get wrong.
_NO_KB_REPLY = {
    "en": "Please contact our office directly for this.",
    "ur-roman": "Is ke liye baraye meherbani office se directly raabta karein.",
}


def _lang(state: TurnState) -> Language:
    return state.language or "en"


def _office_blocks(c: Content) -> list[Block]:
    o = c.office
    return [
        Block(kind="contact", data={"name": o.agency_name, "ptcl": o.ptcl, "mobile": o.mobile}),
        Block(kind="location", data={"name": o.agency_name, "address": o.address, "lat": o.lat, "lon": o.lon}),
    ]


def _package_list_block(c: Content) -> Block:
    return Block(kind="list", data={"items": [
        {"id": p.id, "title": p.name, "description": price(p.price_pkr)} for p in c.packages
    ]})


def handoff(state: TurnState, runtime: Runtime) -> dict:
    reason = state.out_of_scope_reason
    # A failed stage always gets the plain office handoff (T7).
    tid = "T7" if state.error else HANDOFF_TEMPLATE.get(reason, "T7")
    lang = _lang(state)
    update = {"answered_by": "handoff", "template_id": tid}
    try:
        c = content(runtime.context.kb)
        text = render(c.templates[tid][lang], office_slots(c.office, lang))
        return update | {"reply": Reply(text=text, blocks=_office_blocks(c))}
    except Exception as e:
        log.error("handoff could not render %s: %s: %s", tid, type(e).__name__, e)
        return update | {
            "template_id": None,
            "error": state.error or f"handoff: {type(e).__name__}",
            "reply": Reply(text=_NO_KB_REPLY[lang]),
        }


def _choose(state: TurnState, c: Content) -> tuple[str, str, list[Block]]:
    """(template id, text, blocks) for a template intent."""
    lang = _lang(state)
    tpl = lambda tid: c.templates[tid][lang]  # noqa: E731
    pkgs = [p for p in (c.package(pid) for pid in state.package_ids) if p]
    intent = state.intent

    if intent == "greeting":
        return "T1", render(tpl("T1"), {"agency_name": c.office.agency_name}), []

    if intent == "documents":
        return "T6", render(tpl("T6"), {}), []

    if intent == "acknowledgement":
        return "T11", render(tpl("T11"), {}), []

    if intent == "budget_match" and state.budget_pkr is not None:
        fit = best_fit(c.packages, state.budget_pkr)
        slots = {"budget": price(state.budget_pkr)}
        if fit:
            return "T5", render(tpl("T5"), slots | package_slots(fit, lang)), []
        cheapest = min(c.packages, key=lambda p: p.price_pkr)
        slots |= {"cheapest_name": cheapest.name, "cheapest_price": price(cheapest.price_pkr)}
        return "T5", render(tpl("T5"), slots, none=True), []

    if intent in ("package_detail", "compare") and len(pkgs) >= 2:
        return "T4", render(tpl("T4"), compare_slots(pkgs[0], pkgs[1], lang)), []

    if intent in ("package_detail", "compare") and len(pkgs) == 1:
        return "T3", render(tpl("T3"), package_slots(pkgs[0], lang)), []

    if intent in ("package_detail", "compare", "clarify"):
        return "T9", render(tpl("T9"), {}), [_package_list_block(c)]

    # package_list, and a budget question with no amount we could read
    items = [{"package_name": p.name, "nights": p.nights, "price": price(p.price_pkr)} for p in c.packages]
    return "T2", render(tpl("T2"), {"count": len(c.packages)}, items=items), [_package_list_block(c)]


def template(state: TurnState, runtime: Runtime) -> dict:
    try:
        tid, text, blocks = _choose(state, content(runtime.context.kb))
    except Exception as e:
        log.error("template failed for intent %s: %s: %s", state.intent, type(e).__name__, e)
        return handoff(state.model_copy(update={"error": f"template: {type(e).__name__}"}), runtime) | {
            "error": f"template: {type(e).__name__}"
        }
    return {"answered_by": "template", "template_id": tid, "reply": Reply(text=text, blocks=blocks)}
