"""Deterministic language decision for clear-cut messages."""

import pytest

from app.core import core
from app.kb import load_kb
from app.language import clear_language
from tests.fakes import fixed

KB = load_kb()


@pytest.mark.parametrize("text, lang", [
    ("what packages are you offering", "en"),
    ("What documents do I need for the visa?", "en"),
    ("How much is the premium package", "en"),
    ("Umrah packages kya hain?", "ur-roman"),
    ("premium ka rate kya hai", "ur-roman"),
    ("mere paas sawa teen lakh hain", None),   # one Urdu function word only
    ("ok", None),
    ("price?", None),
    ("what is premium ka rate", None),         # mixed: the model decides
    ("is package mein kya hai", "ur-roman"),   # "is" is not counted as English
    ("Assalam o Alaikum", None),
])
def test_clear_language(text, lang):
    assert clear_language(text) == lang


@pytest.mark.parametrize("text", [
    "konsy packages offer kr rahy hn ap",
    "premium ka rate btao na",
    "mjhe economy wala chahye",
    "ap ka office kahan hy",
])
def test_chat_spellings_read_as_roman_urdu(text):
    assert clear_language(text) == "ur-roman"


def test_full_roman_urdu_message_switches_an_english_thread():
    # Seen live: first message English, second Roman Urdu, reply stayed English.
    s = core("konsy packages offer kr rahy hn ap", [], "en", KB,
             understander=fixed(intent="package_list", language="en"))
    assert s.language == "ur-roman" and s.language_sticky
    assert s.reply.text.startswith("Hamare paas abhi 5 Umrah packages hain")


def test_full_english_message_switches_a_roman_urdu_thread():
    s = core("what packages are you offering", [], "ur-roman", KB,
             understander=fixed(intent="package_list", language="ur-roman"))
    assert s.language == "en"


@pytest.mark.parametrize("text", ["ok", "theek hai", "thanks", "price kya hai"])
def test_short_reply_never_switches_the_thread(text):
    s = core(text, [], "en", KB, understander=fixed(intent="acknowledgement", language="ur-roman"))
    assert s.language == "en"


def test_weak_model_wrong_on_clear_english_is_overridden():
    # Seen live: the Ollama fallback called this Roman Urdu.
    s = core("what packages are you offering", [], None, KB,
             understander=fixed(intent="package_list", language="ur-roman"))
    assert s.language == "en" and s.reply.text.startswith("We currently have")
    assert s.language_disagreement


def test_model_decides_when_message_is_mixed():
    s = core("what is premium ka rate", [], None, KB, understander=fixed(intent="package_list", language="ur-roman"))
    assert s.language == "ur-roman" and not s.language_disagreement


def test_session_language_wins_over_a_mixed_message():
    s = core("what is premium ka rate", [], "ur-roman", KB,
             understander=fixed(intent="package_list", language="en"))
    assert s.language == "ur-roman"
