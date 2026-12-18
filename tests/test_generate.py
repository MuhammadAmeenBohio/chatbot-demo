"""Task 1.6: grounded generation path (offline, fake models)."""

import pytest

from app.core import core
from app.generate import build_messages, style_for_prompt
from app.kb import load_kb
from app.state import Turn, TurnState
from tests.fakes import answer, failing, fixed, not_in_documents

KB = load_kb()


def run(generator, lang="en", text="Is there a lift in the Madinah hotel?", **understood):
    understood.setdefault("intent", "general_question")
    return core(text, [], lang, KB, understander=fixed(**understood), generator=generator)


# --- outcomes -----------------------------------------------------------------------


def test_answer_from_documents_is_sent():
    s = run(answer("Yes, *Elaf Ajyad* is about 400 m from Haram.", sources=["hotels-transport", "nope"]))
    assert s.answered_by == "generation" and s.template_id is None
    assert s.reply.text == "Yes, *Elaf Ajyad* is about 400 m from Haram."
    assert s.sources == ["hotels-transport"]  # unknown doc ids dropped
    assert s.error is None


def test_not_in_documents_becomes_out_of_data_handoff():
    s = run(not_in_documents, lang="ur-roman")
    assert s.answered_by == "handoff" and s.template_id == "T8"
    assert s.out_of_scope_reason == "out_of_data"
    assert "021-3456 7890" in s.reply.text
    assert s.error is None


def test_blank_reply_treated_as_not_in_documents():
    s = run(answer(reply="   "))
    assert s.template_id == "T8"


def test_failed_call_becomes_office_handoff():
    s = run(failing)
    assert s.answered_by == "handoff" and s.template_id == "T7"
    assert s.error == "generate: TimeoutError"


def test_tokens_add_up_across_both_calls():
    s = run(answer())
    assert (s.tokens_in, s.tokens_out) == (100 + 7000, 20 + 80)


def test_card_cannot_answer_field_goes_to_generation():
    s = run(answer("Departs from Karachi."), intent="package_detail",
            package_ids=["umrah-economy-14"], field="departure")
    assert s.answered_by == "generation"


def test_acknowledgement_is_a_template_not_a_model_call():
    s = run(failing, lang="ur-roman", text="ok", intent="acknowledgement")
    assert s.template_id == "T11"
    assert s.reply.text == "Theek hai. Koi aur sawal ho to poochein."


# --- prompt --------------------------------------------------------------------------


def _prompt(lang="ur-roman", text="madinah hotel mein lift hai?", history=()):
    msgs = build_messages(TurnState(text=text, language=lang, history=list(history)), KB, "Al-Noor Travels & Tours")
    return msgs[0].content, msgs[1].content


def test_prompt_carries_every_fact_document():
    system, _ = _prompt()
    for d in KB.fact_docs:
        assert f'<document id="{d.doc_id}"' in system


def test_prompt_has_style_rules_and_examples_but_not_templates():
    style = style_for_prompt(KB.style_guide.body)
    assert "Banned words" in style and "kripya" in style
    assert "Few-shot examples" in style
    assert "## T3 Single package detail" not in style
    assert "{package_name}" not in style


@pytest.mark.parametrize("lang, name", [("en", "English"), ("ur-roman", "Roman Urdu")])
def test_prompt_names_the_reply_language(lang, name):
    system, user = _prompt(lang)
    assert f"Reply in {name}" in system and f"Reply in {name}" in user


def test_prompt_includes_conversation():
    _, user = _prompt(history=[Turn(role="user", text="premium ka batao"), Turn(role="bot", text="*Premium Umrah*")])
    assert "user: premium ka batao" in user and "bot: *Premium Umrah*" in user


def test_prompt_states_the_grounding_rules():
    system, _ = _prompt()
    assert "Answer from the documents" in system
    assert "Wa Alaikum Assalam" in system
    assert "set answerable to false" in system
    assert "Never use Urdu or Arabic script" in system
