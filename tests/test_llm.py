"""Model configuration and the fallback chain (offline: no provider called)."""

import pytest
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from app import llm


class Schema(BaseModel):
    answer: str


class FakeModel:
    """Stands in for a chat model: with_structured_output returns a runnable
    that either fails or returns LangChain's include_raw shape."""

    def __init__(self, label, behaviour):
        self.label, self.behaviour = label, behaviour

    def with_structured_output(self, schema, **kw):
        def call(messages):
            if self.behaviour == "raise":
                raise RuntimeError(f"{self.label} refused (429)")
            if self.behaviour == "garbage":
                return {"raw": None, "parsed": None, "parsing_error": ValueError("bad json")}
            return {"raw": None, "parsed": schema(answer=self.label), "parsing_error": None}
        return RunnableLambda(call)


@pytest.fixture
def fakes(monkeypatch):
    behaviours: dict[str, str] = {}

    def build(role, provider, model):
        return FakeModel(f"{provider}:{model}", behaviours.get(f"{provider}:{model}", "ok"))

    monkeypatch.setattr(llm, "build_model", build)
    llm.structured_chain.cache_clear()
    for k in ("UNDERSTAND_PROVIDER", "UNDERSTAND_MODEL", "UNDERSTAND_FALLBACKS"):
        monkeypatch.delenv(k, raising=False)
    yield behaviours
    llm.structured_chain.cache_clear()


def test_fallback_specs_parse_provider_and_model(monkeypatch):
    monkeypatch.setenv("UNDERSTAND_FALLBACKS", "groq:openai/gpt-oss-20b, ollama:llama3.2:3b")
    assert llm.fallback_specs("understand") == [("groq", "openai/gpt-oss-20b"), ("ollama", "llama3.2:3b")]


def test_default_fallback_is_a_second_openai_model(monkeypatch):
    monkeypatch.delenv("GENERATE_FALLBACKS", raising=False)
    assert llm.fallback_specs("generate") == [("openai", "gpt-4.1-mini")]


def test_empty_setting_disables_fallback(monkeypatch):
    monkeypatch.setenv("UNDERSTAND_FALLBACKS", "")
    assert llm.fallback_specs("understand") == []


def test_chain_has_no_repeats(monkeypatch):
    monkeypatch.setenv("UNDERSTAND_PROVIDER", "ollama")
    monkeypatch.setenv("UNDERSTAND_MODEL", "llama3.2:3b")
    monkeypatch.setenv("UNDERSTAND_FALLBACKS", "ollama:llama3.2:3b")
    assert llm.model_chain("understand") == [("ollama", "llama3.2:3b")]


def test_primary_answers_when_it_works(fakes):
    out = llm.structured_chain("understand", Schema).invoke([])
    assert out["model"] == "openai:gpt-5.4-mini"
    assert out["parsed"].answer == "openai:gpt-5.4-mini"


def test_quota_error_falls_back(fakes):
    fakes["openai:gpt-5.4-mini"] = "raise"
    out = llm.structured_chain("understand", Schema).invoke([])
    assert out["model"] == "openai:gpt-4.1-mini"


def test_unparseable_output_falls_back(fakes):
    fakes["openai:gpt-5.4-mini"] = "garbage"
    assert llm.structured_chain("understand", Schema).invoke([])["model"] == "openai:gpt-4.1-mini"


def test_every_model_failing_raises(fakes):
    fakes["openai:gpt-5.4-mini"] = "raise"
    fakes["openai:gpt-4.1-mini"] = "raise"
    with pytest.raises(RuntimeError):
        llm.structured_chain("understand", Schema).invoke([])
