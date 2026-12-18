"""Offline stand-ins for the model, so the default test run never calls Groq."""

from app.generate import GenerateOutput, GenerateResult
from app.language import roman_urdu_hint
from app.understand import UnderstandOutput, UnderstandResult


def result(**kw) -> UnderstandResult:
    base = dict(
        intent="general_question", reason_code=None, package_ids=[], field=None,
        budget_text=None, language="en", language_switch=None,
    )
    return UnderstandResult(**(base | kw))


def fixed(**kw):
    """An Understander that always returns the same classification."""
    def fn(messages):
        return UnderstandOutput(result=result(**kw), tokens_in=100, tokens_out=20)
    return fn


def heuristic(messages):
    """An Understander that guesses language from function words only."""
    text = messages[-1].content.rsplit("## Current customer message\n", 1)[-1]
    lang = "ur-roman" if roman_urdu_hint(text) else "en"
    return UnderstandOutput(result=result(language=lang))


def failing(messages):
    raise TimeoutError("simulated provider timeout")


def answer(reply: str = "Canned answer.", sources=("faq",), answerable: bool = True):
    """A Generator that always returns the same answer."""
    def fn(messages):
        return GenerateOutput(
            result=GenerateResult(answerable=answerable, sources=list(sources), reply=reply),
            tokens_in=7000, tokens_out=80,
        )
    return fn


not_in_documents = answer(reply="", sources=(), answerable=False)


def drafts(*replies: str):
    """A Generator that returns the given replies in turn, recording the
    messages it was sent (to check the regeneration prompt)."""
    calls: list[list] = []

    def fn(messages):
        calls.append(messages)
        return answer(replies[min(len(calls), len(replies)) - 1])(messages)

    fn.calls = calls
    return fn
