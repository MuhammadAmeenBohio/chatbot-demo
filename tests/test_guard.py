"""Task 1.7: guard layer."""

import pytest

from app.core import core
from app.guard import (
    allowed_numbers, banned_in, banned_words, foreign_script_chars, language_ok, numbers_in,
)
from app.kb import load_kb
from tests.fakes import answer, drafts, fixed

KB = load_kb()
ALLOWED = allowed_numbers(KB, [])


def run(generator, lang="en", text="Tell me about the hotels", history=(), **understood):
    understood.setdefault("intent", "general_question")
    return core(text, list(history), lang, KB, understander=fixed(**understood), generator=generator)


# --- numbers -------------------------------------------------------------------------


def test_numbers_normalised():
    assert numbers_in("PKR 285,000 and 285000 and Rs 3,00,000") == {"285000", "300000"}
    assert numbers_in("teen lakh") == {"300000"}
    assert numbers_in("1.2 km, 1.50") == {"1.2", "1.5"}


@pytest.mark.parametrize("n", ["285000", "545000", "900", "1.2", "3456", "7890", "10", "8", "14", "5", "7"])
def test_kb_numbers_allowed(n):
    assert n in ALLOWED


def test_office_phone_allowed():
    assert numbers_in("021-3456 7890, 0300-1234567") <= ALLOWED


def test_kb_number_words_allowed():
    assert "2" in ALLOWED  # "Two passport size photographs"


@pytest.mark.parametrize("n", ["310000", "250000", "99", "1000000"])
def test_numbers_not_in_kb_rejected(n):
    assert n not in ALLOWED


def test_customer_numbers_allowed_including_spoken_budgets():
    allowed = allowed_numbers(KB, ["mere paas sawa teen lakh hain", "hum 6 log hain"])
    assert {"325000", "6"} <= allowed


# --- script ------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "Economy Umrah PKR 285,000 hai, InshaAllah.",
    "*Premium* _Umrah_ ~old~ 👍 — “quotes” café",
])
def test_latin_text_passes(text):
    assert foreign_script_chars(text) == []


@pytest.mark.parametrize("text", [
    "Economy Umrah ki qeemat ہے",       # Urdu
    "Price: कीमत 285000",               # Devanagari
    "ਪੈਕੇਜ package",                     # Gurmukhi
    "价格 PKR",                          # CJK
    "PKR ٢٨٥",                           # Arabic-Indic digits
])
def test_other_scripts_fail(text):
    assert foreign_script_chars(text)


# --- banned words ------------------------------------------------------------------------


def test_banned_list_read_from_style_guide():
    assert {"kripya", "dhanyavaad", "sampark", "karyalay"} <= banned_words(KB)


def test_banned_word_found_as_whole_word():
    b = banned_words(KB)
    assert banned_in("Kripya office se sampark karein", b) == ["kripya", "sampark"]
    assert banned_in("Samayra hotel", b) == []


# --- language ------------------------------------------------------------------------------


@pytest.mark.parametrize("text, lang, ok", [
    ("Economy Umrah ki flight Karachi se jati hai.", "ur-roman", True),
    ("The Economy Umrah flight departs from Karachi.", "ur-roman", False),
    ("Theek hai.", "ur-roman", True),
    ("The Economy Umrah flight departs from Karachi.", "en", True),
    ("Economy Umrah ki flight Karachi se jati hai.", "en", False),
])
def test_language_check(text, lang, ok):
    assert language_ok(text, lang) is ok


# --- the stage, end to end ---------------------------------------------------------------------


def test_clean_generated_reply_passes_first_time():
    s = run(answer("Al Kiswah Towers is about 900 m from Haram, with a shuttle."))
    v = s.validation
    assert (v.numbers_ok, v.script_ok, v.banned_words_ok, v.language_match, v.single_message_ok) == (True,) * 5
    assert v.attempts == 1 and s.answered_by == "generation" and not s.guard_fallback


def test_bad_draft_is_regenerated_once_with_the_reason():
    gen = drafts("The hotel is 260 m from Haram.", "The hotel is about 900 m from Haram.")
    s = run(gen)
    assert len(gen.calls) == 2
    retry_prompt = gen.calls[1][-1].content
    assert "previous reply was rejected" in retry_prompt
    assert "not in the documents: 260" in retry_prompt
    assert s.reply.text == "The hotel is about 900 m from Haram."
    assert s.validation.attempts == 2 and s.validation.numbers_ok
    assert s.answered_by == "generation" and not s.guard_fallback


def test_two_bad_drafts_fall_back_to_t8():
    gen = drafts("Baggage is 30 kg.", "Baggage is 40 kg.")
    s = run(gen, lang="en")
    assert len(gen.calls) == 2
    assert s.answered_by == "handoff" and s.template_id == "T8"
    assert s.guard_fallback and s.validation.numbers_ok is False
    assert "30" not in s.reply.text and "40" not in s.reply.text


@pytest.mark.parametrize("draft", [
    "Economy Umrah ki qeemat ہے",
    "Kripya office se sampark karein, shukriya hai.",
    "This is English, not Roman Urdu, so it fails the language check here.",
])
def test_each_failure_type_triggers_regeneration(draft):
    gen = drafts(draft, "Theek hai, Economy Umrah ki flight Karachi se jati hai.")
    s = run(gen, lang="ur-roman", text="economy ki flight kahan se jati hai")
    assert len(gen.calls) == 2 and s.answered_by == "generation"


def test_echoing_the_customers_budget_is_allowed():
    s = run(answer("Aap ke PKR 325,000 ke budget mein Economy Umrah aa jata hai."),
            lang="ur-roman", text="mere paas sawa teen lakh hain")
    assert s.validation.numbers_ok and s.validation.attempts == 1


def test_number_from_an_earlier_customer_message_is_allowed():
    s = run(answer("For 6 people, please contact the office for a group rate."),
            history=[{"role": "user", "text": "we are 6 people"}])
    assert s.validation.numbers_ok


def test_number_from_an_earlier_bot_reply_is_not_trusted():
    s = run(drafts("It costs PKR 250,000.", "Please ask the office."),
            history=[{"role": "bot", "text": "It costs PKR 250,000."}])
    assert s.validation.attempts == 2


def test_template_replies_are_checked_but_not_blocked():
    s = run(answer(), intent="package_list")
    assert s.answered_by == "template" and s.validation.numbers_ok
    assert s.validation.attempts == 0


def test_failed_regeneration_call_becomes_office_handoff():
    calls = []

    def first_bad_then_down(messages):
        calls.append(1)
        if len(calls) == 1:
            return answer("It is 999 m away.")(messages)
        raise TimeoutError("provider down")

    s = run(first_bad_then_down)
    assert s.template_id == "T7" and s.error == "generate: TimeoutError"
