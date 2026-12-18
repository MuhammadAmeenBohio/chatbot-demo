"""Live checks of the generation call against the configured model.

Skipped by default. Run with:  RUN_LIVE=1 uv run pytest tests/test_generate_live.py -v
Calls only the generation model (Understand is faked), so each case is one call.
A smoke test for task 1.6, not the forty case eval set (task 0.6).
"""

import os
import re
import time

import pytest

from app.core import core
from app.kb import load_kb
from app.language import has_urdu_script
from tests.fakes import fixed

pytestmark = pytest.mark.skipif(not os.environ.get("RUN_LIVE"), reason="set RUN_LIVE=1 to call the model")

KB = load_kb()
KB_NUMBERS = {n.replace(",", "") for d in KB.docs.values() for n in re.findall(r"\d[\d,]*", d.body)}
BANNED = re.compile(
    r"\b(kripya|dhanyavaad|samay|prashn|uttar|mulya|vyakti|sahayata|mahatvapurn|upasthit"
    r"|nivedan|dhanyvad|sujhav|karyalay|sampark)\b", re.I)

# Groq on_demand tier: 8,000 tokens/min on gpt-oss-120b; one generation call is
# ~6,000 tokens, so one call per minute.
PACE_S = float(os.environ.get("LIVE_GEN_PACE_S", "65"))


@pytest.fixture(autouse=True)
def _pace():
    yield
    time.sleep(PACE_S)


def run(text, lang, **understood):
    understood.setdefault("intent", "general_question")
    s = core(text, [], lang, KB, understander=fixed(language=lang, **understood))
    print(f"\n[{lang}] {text}\n-> {s.answered_by} {s.template_id} sources={s.sources} "
          f"tokens={s.tokens_in}/{s.tokens_out} error={s.error}\n"
          f"guard={s.validation.model_dump()} fallback={s.guard_fallback}\n{s.reply.text}")
    return s


def check_answer(s, must_contain: list[str]):
    assert s.error is None
    assert s.answered_by == "generation", s.reply.text
    text = s.reply.text
    assert not has_urdu_script(text)
    assert not BANNED.search(text)
    for n in re.findall(r"\d[\d,]*", text):
        assert n.replace(",", "") in KB_NUMBERS, f"number {n} not in the KB"
    for word in must_contain:
        assert word.lower() in text.lower(), word
    assert s.sources
    v = s.validation  # the guard (1.7) passed the reply that was sent
    assert (v.numbers_ok, v.script_ok, v.banned_words_ok, v.language_match, v.single_message_ok) == (True,) * 5


def test_ziyarat_places_roman_urdu():
    s = run("Madinah mein ziyarat mein kaun kaun si jagah dikhate hain?", "ur-roman")
    check_answer(s, ["Quba", "Uhud"])


def test_meals_not_included_english():
    s = run("Does the economy package include meals?", "en",
            intent="package_detail", package_ids=["umrah-economy-14"], field="meals")
    check_answer(s, ["not"])


def test_departure_city_roman_urdu():
    s = run("economy wale ki flight kis city se jati hai?", "ur-roman",
            intent="package_detail", package_ids=["umrah-economy-14"], field="departure")
    check_answer(s, ["Karachi"])


def test_unknown_fact_is_not_guessed_english():
    s = run("Is there a lift in the Madinah hotel of the standard package?", "en")
    assert s.template_id == "T8", s.reply.text


def test_unknown_number_is_not_guessed_roman_urdu():
    s = run("baggage allowance kitne kg hai?", "ur-roman")
    assert s.template_id == "T8", s.reply.text
