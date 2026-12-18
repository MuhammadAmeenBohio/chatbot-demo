import pytest

from app import generate
from tests.fakes import answer


@pytest.fixture(autouse=True)
def trace_to_tmp(tmp_path, monkeypatch):
    """Tests never write to the real logs/traces.jsonl."""
    monkeypatch.setenv("TRACE_FILE", str(tmp_path / "traces.jsonl"))
    return tmp_path / "traces.jsonl"


@pytest.fixture(autouse=True)
def offline_generator(request, monkeypatch):
    """Offline tests never reach the provider: a turn routed to generation
    without an explicit generator gets a canned answer. Live tests (files
    named *_live.py) keep the real model."""
    if not request.node.path.name.endswith("_live.py"):
        monkeypatch.setattr(generate, "llm_generator", answer())
