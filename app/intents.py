"""Intent and reason-code vocabulary, and the single routing decision.

Reason codes mirror the handoff table in Docs/07-office-and-contact.md.
Template intents map to the authored templates in Docs/08 (T1-T6, T9).
Anything else goes to grounded generation.
"""

from typing import Literal

ReasonCode = Literal[
    "flight_booking",
    "ticket_issue_or_date_change",
    "visa_only_request",
    "hotel_only_request",
    "payment_or_refund",
    "seat_confirmation",
    "custom_or_group_quote",
    "hajj_enquiry",
    "complaint",
    "religious_ruling",
    "out_of_data",
]

REASON_CODES: frozenset[str] = frozenset(ReasonCode.__args__)

# Known intents answered by an authored template, with the template they use.
# Greetings are not here: the model answers them, so a salam gets
# "Wa Alaikum Assalam" and a greeting with a question gets an answer.
TEMPLATE_INTENTS: dict[str, str] = {
    "package_list": "T2",
    "package_detail": "T3",
    "compare": "T4",
    "budget_match": "T5",
    "documents": "T6",
    "clarify": "T9",
    "acknowledgement": "T11",  # "ok", "shukriya": no 7,000-token model call for these
}

# Handoff reason codes that use a dedicated template instead of T7.
HANDOFF_TEMPLATE: dict[str, str] = {
    "out_of_data": "T8",
    "religious_ruling": "T10",
}

# Package fields the T3 card shows. A package_detail question about any other
# field (excludes, departure, availability, transport, meals, ziyarat) is
# answered by grounded generation, not by a card that does not answer it.
CARD_FIELDS: frozenset[str | None] = frozenset(
    {None, "price", "hotel", "distance", "duration", "room", "includes"}
)

Route = Literal["handoff", "template", "generate"]


def route_on_intent(
    intent: str | None, reason: str | None, error: str | None = None, field: str | None = None
) -> Route:
    """The only branch in the pipeline. Language never affects it. A failed
    stage degrades to the office handoff, which is always correct."""
    if error is not None or reason is not None:
        return "handoff"
    if intent == "package_detail" and field not in CARD_FIELDS:
        return "generate"
    if intent in TEMPLATE_INTENTS:
        return "template"
    return "generate"
