import json
import logging

import pytest

from app.core import build_graph, core
from app.intents import REASON_CODES, TEMPLATE_INTENTS, route_on_intent
from app.kb import load_kb
from tests.fakes import heuristic

KB = load_kb()


def run(text, **kw):
    kw.setdefault("history", [])
    kw.setdefault("language", None)
    kw.setdefault("understander", heuristic)
    return core(text, kw.pop("history"), kw.pop("language"), KB, **kw)


def graph_with_understand(**update):
    """A graph whose understand stage returns a fixed result."""
    return build_graph({"understand": lambda state: dict(update)})


# --- end to end ------------------------------------------------------------


def test_returns_reply_and_populated_state():
    s = run("What is the price of the premium package?")
    assert s.reply is not None and s.reply.text
    assert s.language == "en"
    assert s.language_source == "detected"
    assert s.kb_version == KB.version
    assert s.answered_by == "generation"  # fake classifies as general_question


def test_session_language_is_kept_even_for_short_english_reply():
    s = run("ok", language="ur-roman")
    assert s.language == "ur-roman"
    assert s.language_source == "session"


def test_roman_urdu_detected_by_stub():
    s = run("premium package ka rate kya hai")
    assert s.language == "ur-roman"


def test_urdu_script_input_answered_in_roman_urdu():
    s = run("پریمیم پیکج کی قیمت کیا ہے")
    assert s.language == "ur-roman"
    assert s.language_source == "detected"


def test_history_trimmed_to_last_eight_turns():
    history = [{"role": "user", "text": str(i)} for i in range(12)]
    s = run("hello", history=history)
    assert [t.text for t in s.history] == [str(i) for i in range(4, 12)]


# --- preflight early exits -------------------------------------------------


def test_escalated_thread_sends_nothing():
    s = run("hello", escalated=True)
    assert s.exit_reason == "escalated"
    assert s.reply is None


def test_duplicate_message_id_sends_nothing():
    seen: set[str] = set()
    first = run("hello", message_id="m1", seen_message_ids=seen)
    second = run("hello", message_id="m1", seen_message_ids=seen)
    assert first.reply is not None
    assert second.exit_reason == "duplicate" and second.reply is None


def test_empty_message_sends_nothing():
    s = run("   ")
    assert s.exit_reason == "empty" and s.reply is None


# --- the single branch -----------------------------------------------------


@pytest.mark.parametrize("reason", sorted(REASON_CODES))
def test_every_reason_code_routes_to_handoff(reason):
    assert route_on_intent("anything", reason) == "handoff"


@pytest.mark.parametrize("intent", sorted(TEMPLATE_INTENTS))
def test_known_intents_route_to_template(intent):
    assert route_on_intent(intent, None) == "template"


@pytest.mark.parametrize("field", ["excludes", "departure", "availability", "transport", "meals", "ziyarat"])
def test_package_question_the_card_cannot_answer_goes_to_generation(field):
    assert route_on_intent("package_detail", None, field=field) == "generate"


@pytest.mark.parametrize("field", [None, "price", "hotel", "distance", "duration", "room", "includes"])
def test_package_question_the_card_answers_stays_template(field):
    assert route_on_intent("package_detail", None, field=field) == "template"


def test_unknown_intent_routes_to_generation():
    assert route_on_intent("hotel_facilities", None) == "generate"
    assert route_on_intent(None, None) == "generate"


def test_language_never_changes_the_route():
    g = graph_with_understand(intent="package_list")
    en = run("show packages", language="en", graph=g)
    ur = run("packages dikhao", language="ur-roman", graph=g)
    assert en.answered_by == ur.answered_by == "template"
    assert en.template_id == ur.template_id == "T2"


@pytest.mark.parametrize(
    "reason, template_id",
    [("flight_booking", "T7"), ("out_of_data", "T8"), ("religious_ruling", "T10")],
)
def test_handoff_picks_template_and_attaches_contact(reason, template_id):
    g = graph_with_understand(intent="x", out_of_scope_reason=reason, language="en")
    s = run("x", graph=g)
    assert s.answered_by == "handoff"
    assert s.template_id == template_id
    assert {b.kind for b in s.reply.blocks} == {"contact", "location"}


# --- turn log --------------------------------------------------------------


def test_log_row_has_sds_columns_and_no_message_content(caplog):
    with caplog.at_level(logging.INFO, logger="turnlog"):
        run("secret customer text", user_id="923001234567")
    row = json.loads(caplog.records[-1].getMessage())
    for col in (
        "ts", "user_hash", "language", "language_source", "intent", "reason_code",
        "answered_by", "kb_version", "validator_result", "latency_ms",
        "tokens_in", "tokens_out",
    ):
        assert col in row
    raw = caplog.records[-1].getMessage()
    assert "secret customer text" not in raw
    assert "923001234567" not in raw


def test_early_exit_never_claims_a_check_passed():
    s = run("   ")
    v = s.validation.model_dump()
    v.pop("attempts")
    assert all(x is None for x in v.values())


def test_every_reply_is_checked():
    s = run("hello")
    assert s.validation.numbers_ok is not None and s.validation.language_match is not None
