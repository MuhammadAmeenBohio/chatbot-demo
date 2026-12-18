"""Development trace file (logs/traces.jsonl)."""

import json
from types import SimpleNamespace

from app.core import core
from app.kb import load_kb
from app.llm import reasoning_text
from tests.fakes import drafts, fixed

KB = load_kb()


def last_trace(path):
    return json.loads(path.read_text(encoding="utf-8").splitlines()[-1])


def test_one_line_per_turn_with_route_and_reply(trace_to_tmp):
    core("Umrah packages kya hain?", [], None, KB, understander=fixed(intent="package_list", language="ur-roman"))
    core("ok", [], "ur-roman", KB, understander=fixed(intent="acknowledgement"))
    lines = trace_to_tmp.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    t = json.loads(lines[0])
    assert t["input"]["text"] == "Umrah packages kya hain?"
    assert t["route"]["template_id"] == "T2" and t["language"]["result"] == "ur-roman"
    assert t["reply"]["text"].startswith("Hamare paas")
    stages = [s["stage"] for s in t["steps"]]
    assert stages == ["understand", "guard"]


def test_understand_step_shows_model_output_and_code_corrections(trace_to_tmp):
    # The model put a reason code on a greeting; the trace shows both.
    core("Assalam o Alaikum", [], None, KB,
         understander=fixed(intent="greeting", reason_code="out_of_data", language="ur-roman"))
    step = last_trace(trace_to_tmp)["steps"][0]
    assert step["model_output"]["reason_code"] == "out_of_data"
    assert step["applied"]["out_of_scope_reason"] is None


def test_regeneration_traced_with_retry_reason_and_guard_actions(trace_to_tmp):
    gen = drafts("The hotel is 260 m from Haram.", "The hotel is about 900 m from Haram.")
    core("Tell me about the economy hotels", [], "en", KB,
         understander=fixed(intent="general_question"), generator=gen)
    t = last_trace(trace_to_tmp)
    stages = [(s["stage"], s.get("attempt"), s.get("action")) for s in t["steps"]]
    assert stages == [("understand", None, None), ("generate", 1, None), ("guard", None, "regenerate"),
                      ("generate", 2, None), ("guard", None, "pass")]
    assert "260" in t["steps"][3]["retry_reason"]
    assert t["steps"][2]["problems"] == ["these numbers are not in the documents: 260"]


def test_failed_model_call_traced(trace_to_tmp):
    from tests.fakes import failing
    core("hello there friend", [], None, KB, understander=failing)
    step = last_trace(trace_to_tmp)["steps"][0]
    assert step["stage"] == "understand" and "TimeoutError" in step["error"]


def test_empty_setting_turns_trace_off(trace_to_tmp, monkeypatch):
    monkeypatch.setenv("TRACE_FILE", "")
    core("ok", [], "en", KB, understander=fixed(intent="acknowledgement"))
    assert not trace_to_tmp.exists()


def test_reasoning_read_from_groq_and_openai_shapes():
    groq = SimpleNamespace(additional_kwargs={"reasoning_content": "The user asks for prices."}, content="{}")
    openai = SimpleNamespace(additional_kwargs={}, content=[
        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Customer wants packages."}]},
        {"type": "text", "text": "{}"},
    ])
    plain = SimpleNamespace(additional_kwargs={}, content="{}")
    assert reasoning_text(groq) == "The user asks for prices."
    assert reasoning_text(openai) == "Customer wants packages."
    assert reasoning_text(plain) is None
