import pytest

from app.core import core
from app.kb import load_kb
from app.state import Turn, TurnState
from app.understand import apply_result, build_messages
from tests.fakes import failing, fixed, result


@pytest.fixture(scope="module")
def kb():
    return load_kb()


def run(kb, text, understander, language=None, history=()):
    return core(text, list(history), language, kb, understander=understander)


# --- mapping the model's JSON onto state -------------------------------------


def test_slots_copied_onto_state(kb):
    s = run(kb, "premium ka hotel kitna door hai", fixed(
        intent="package_detail", package_ids=["umrah-premium-12"], field="distance", language="ur-roman"))
    assert (s.intent, s.package_ids, s.field) == ("package_detail", ["umrah-premium-12"], "distance")
    assert s.answered_by == "template" and s.template_id == "T3"


def test_unknown_package_ids_are_dropped(kb):
    st = TurnState(text="x")
    upd = apply_result(st, result(package_ids=["umrah-premium-12", "umrah-gold-99"]), kb)
    assert upd["package_ids"] == ["umrah-premium-12"]


def test_at_most_two_packages_and_no_duplicates(kb):
    ids = ["umrah-premium-12", "umrah-premium-12", "umrah-economy-14", "umrah-standard-15"]
    upd = apply_result(TurnState(text="x"), result(package_ids=ids), kb)
    assert upd["package_ids"] == ["umrah-premium-12", "umrah-economy-14"]


def test_office_business_without_reason_defaults_to_out_of_data(kb):
    upd = apply_result(TurnState(text="x"), result(intent="office_business"), kb)
    assert upd["out_of_scope_reason"] == "out_of_data"


@pytest.mark.parametrize("intent", ["greeting", "package_list", "budget_match", "general_question", "acknowledgement"])
def test_reason_code_ignored_unless_office_business(kb, intent):
    upd = apply_result(TurnState(text="x"), result(intent=intent, reason_code="out_of_data"), kb)
    assert upd["out_of_scope_reason"] is None


def test_greeting_with_stray_reason_code_still_gets_greeting(kb):
    # Greetings are answered by the model (so a salam gets "Wa Alaikum Assalam"),
    # and a stray reason code must not send them to the office.
    s = run(kb, "Assalam o Alaikum", fixed(intent="greeting", reason_code="out_of_data", language="ur-roman"))
    assert s.out_of_scope_reason is None
    assert s.answered_by == "generation"


def test_budget_not_in_the_message_is_dropped(kb):
    # Live: the model copied a price from the conversation as the budget.
    s = run(kb, "mere paas dhai lakh hain", fixed(intent="budget_match", budget_text="PKR 545,000"))
    assert s.budget_text is None and s.budget_pkr == 250_000


def test_budget_ignored_on_other_intents(kb):
    upd = apply_result(TurnState(text="premium ka hotel kitna door hai"),
                       result(intent="package_detail", budget_text="Haram se 10 km door hai"), kb)
    assert upd["budget_text"] is None and upd["budget_pkr"] is None


@pytest.mark.parametrize("text, ids", [
    ("premium wale mein hotel haram se kitna door hai", ["umrah-premium-12"]),
    ("Economy aur Standard mein kya farq hai", ["umrah-economy-14", "umrah-standard-15"]),
    ("ramadan wala package", ["umrah-ramadan-ashra"]),
    ("land package ka rate", ["umrah-land-only-7"]),
    ("hotel kitna door hai", []),
])
def test_package_named_in_message_used_when_model_gave_none(kb, text, ids):
    upd = apply_result(TurnState(text=text), result(intent="package_detail", package_ids=[]), kb)
    assert upd["package_ids"] == ids


def test_model_package_ids_win_over_mentions(kb):
    upd = apply_result(TurnState(text="premium jaisa but cheaper"),
                       result(intent="package_detail", package_ids=["umrah-standard-15"]), kb)
    assert upd["package_ids"] == ["umrah-standard-15"]


def test_reason_code_routes_to_handoff(kb):
    s = run(kb, "jeddah ka ticket kitne ka hai", fixed(
        intent="office_business", reason_code="flight_booking", language="ur-roman"))
    assert s.answered_by == "handoff" and s.template_id == "T7"
    assert s.out_of_scope_reason == "flight_booking"


def test_budget_text_is_copied_and_parsed_in_code(kb):
    s = run(kb, "mere paas sawa teen lakh hain", fixed(
        intent="budget_match", budget_text="sawa teen lakh", language="ur-roman"))
    assert s.budget_text == "sawa teen lakh"
    assert s.budget_pkr == 325_000


def test_budget_parsed_from_message_when_model_missed_the_span(kb):
    s = run(kb, "mere paas dhai lakh hain", fixed(intent="budget_match", language="ur-roman"))
    assert s.budget_text is None and s.budget_pkr == 250_000


def test_budget_not_guessed_outside_budget_questions(kb):
    s = run(kb, "premium 5 lakh ka hai?", fixed(intent="package_detail", package_ids=["umrah-premium-12"]))
    assert s.budget_pkr is None


def test_unparseable_budget_leaves_number_empty(kb):
    s = run(kb, "budget kam hai", fixed(intent="budget_match", budget_text="kam"))
    assert s.budget_pkr is None


def test_tokens_recorded(kb):
    s = run(kb, "packages batao", fixed(intent="package_list"))
    assert (s.tokens_in, s.tokens_out) == (100, 20)


# --- language stickiness -----------------------------------------------------


def test_session_language_wins_over_model(kb):
    s = run(kb, "ok", fixed(intent="acknowledgement", language="en"), language="ur-roman")
    assert s.language == "ur-roman" and s.language_source == "session"
    assert not s.language_sticky


def test_explicit_switch_overrides_session(kb):
    s = run(kb, "English mein batao", fixed(intent="general_question", language="ur-roman",
                                            language_switch="en"), language="ur-roman")
    assert s.language == "en" and s.language_source == "override" and s.language_sticky


def test_long_first_message_is_sticky(kb):
    s = run(kb, "umrah package ka rate kya hai", fixed(intent="package_list", language="ur-roman"))
    assert s.language == "ur-roman" and s.language_sticky


def test_short_first_message_is_not_sticky(kb):
    s = run(kb, "price?", fixed(intent="package_list", language="en"))
    assert s.language == "en" and not s.language_sticky


def test_long_urdu_script_message_is_sticky_roman_urdu(kb):
    s = run(kb, "پریمیم پیکج کی قیمت کیا ہے", fixed(intent="package_detail", language="ur-roman"))
    assert s.language == "ur-roman" and s.language_sticky


def test_clear_roman_urdu_overrides_model_and_is_flagged(kb):
    s = run(kb, "premium ka rate kya hai bhai", fixed(intent="package_detail", language="en"))
    assert s.language == "ur-roman"  # clear function words decide
    assert s.language_disagreement  # and the model's miss is flagged for review


def test_borderline_message_left_to_model_but_flagged(kb):
    s = run(kb, "premium ka rate", fixed(intent="package_detail", language="en"))
    assert s.language == "en"  # one function word is not clear enough
    assert s.language_disagreement


# --- failure degrades to the office handoff ----------------------------------


def test_model_failure_sends_office_handoff(kb):
    s = run(kb, "premium ka rate kya hai", failing)
    assert s.error == "understand: TimeoutError"
    assert s.answered_by == "handoff" and s.template_id == "T7"
    assert s.language == "ur-roman"  # fallback guess so the handoff is in the right language
    assert s.reply is not None


# --- prompt -------------------------------------------------------------------


def test_prompt_lists_packages_agency_and_history(kb):
    st = TurnState(text="iska rate kya hai", history=[
        Turn(role="user", text="premium ke hotel batao"), Turn(role="bot", text="Swissotel...")])
    system, user = build_messages(st, kb, "Al-Noor Travels & Tours")
    for pid in ("umrah-economy-14", "umrah-premium-12", "umrah-land-only-7"):
        assert pid in system.content
    assert "Al-Noor Travels & Tours" in system.content
    assert "user: premium ke hotel batao" in user.content
    assert user.content.endswith("iska rate kya hai")
