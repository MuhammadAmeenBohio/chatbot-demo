"""The one place that knows which model and provider serve each call.

Changing model is configuration, in .env:

    UNDERSTAND_PROVIDER / UNDERSTAND_MODEL     primary model for each role
    GENERATE_PROVIDER   / GENERATE_MODEL
    UNDERSTAND_FALLBACKS / GENERATE_FALLBACKS  comma-separated "provider:model",
                                               tried in order when the one
                                               before fails (quota, timeout,
                                               bad JSON). Empty = no fallback.

Any provider LangChain's init_chat_model supports works, as long as its
package is installed (langchain-groq, langchain-ollama, later
langchain-openai or langchain-google-genai).
"""

import os
from functools import lru_cache, partial

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable, RunnableLambda

load_dotenv()

DEFAULTS = {
    # OpenAI (OPENAI_API_KEY in .env). gpt-5.4-mini is a reasoning model:
    # max_tokens caps reasoning + answer together, so it is set well above the
    # visible output (understand ~150, generate ~150-350 tokens).
    # Fallback: gpt-4.1-mini, a separate OpenAI model with its own limits.
    # Earlier setups (Groq gpt-oss-120b, local Ollama) still work via .env:
    #   UNDERSTAND_PROVIDER=groq  UNDERSTAND_MODEL=openai/gpt-oss-120b
    "understand": {"model": "gpt-5.4-mini", "provider": "openai", "reasoning_effort": "low",
                   "timeout_s": "20", "max_tokens": "2000", "fallbacks": "openai:gpt-4.1-mini"},
    "generate": {"model": "gpt-5.4-mini", "provider": "openai", "reasoning_effort": "medium",
                 "timeout_s": "45", "max_tokens": "4000", "fallbacks": "openai:gpt-4.1-mini"},
}

# OpenAI models that reason: they take reasoning_effort and reject temperature.
_OPENAI_REASONING = ("gpt-5", "o1", "o3", "o4")

# A local model on a laptop GPU reads a ~6,000-token prompt slowly.
OLLAMA_TIMEOUT_DEFAULT_S = "120"


def model_name(role: str) -> str:
    return os.environ.get(f"{role.upper()}_MODEL", DEFAULTS[role]["model"])


def provider_name(role: str) -> str:
    return os.environ.get(f"{role.upper()}_PROVIDER", DEFAULTS[role]["provider"])


def fallback_specs(role: str) -> list[tuple[str, str]]:
    """[(provider, model), ...] from e.g. "groq:openai/gpt-oss-20b, ollama:llama3.2:3b".
    Split on the first colon only: Ollama model names contain one."""
    raw = os.environ.get(f"{role.upper()}_FALLBACKS")
    raw = DEFAULTS[role]["fallbacks"] if raw is None else raw
    specs = []
    for item in raw.split(","):
        provider, sep, model = item.strip().partition(":")
        if sep and provider and model:
            specs.append((provider.strip(), model.strip()))
    return specs


def model_chain(role: str) -> list[tuple[str, str]]:
    """Primary first, then fallbacks, without repeats."""
    chain = [(provider_name(role), model_name(role))] + fallback_specs(role)
    return list(dict.fromkeys(chain))


def _ollama_reasoning(value: str | None):
    # Ollama remains usable via .env (UNDERSTAND_PROVIDER=ollama ...).
    # Ollama's `reasoning` takes True/False, or low/medium/high for gpt-oss.
    if value is None:
        return None
    v = value.strip().lower()
    if v in ("true", "false"):
        return v == "true"
    return v


@lru_cache(maxsize=None)
def build_model(role: str, provider: str, model: str) -> BaseChatModel:
    d = DEFAULTS[role]
    r = role.upper()
    # The generation prompt is ~6,000 tokens, so it gets a longer default.
    timeout = float(os.environ.get(f"{r}_TIMEOUT_S") or os.environ.get("LLM_TIMEOUT_S") or d["timeout_s"])
    reasoning = os.environ.get(f"{r}_REASONING")
    max_tokens = int(os.environ.get(f"{r}_MAX_TOKENS") or d["max_tokens"])
    kwargs: dict = {"temperature": 0}

    if provider == "ollama":
        # ChatOllama has no timeout/max_retries fields; the timeout goes to
        # the HTTP client. Ollama's default context is 4,096 tokens, too small
        # for the generation prompt.
        kwargs["base_url"] = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
        kwargs["client_kwargs"] = {
            "timeout": max(timeout, float(os.environ.get("OLLAMA_TIMEOUT_S", OLLAMA_TIMEOUT_DEFAULT_S)))
        }
        kwargs["num_ctx"] = int(os.environ.get("OLLAMA_NUM_CTX", "16384"))
        kwargs["num_predict"] = max_tokens
        if reasoning is not None:
            kwargs["reasoning"] = _ollama_reasoning(reasoning)
    else:
        kwargs["timeout"] = timeout
        kwargs["max_retries"] = 1
        kwargs["max_tokens"] = max_tokens
        # reasoning_effort is understood by gpt-oss on Groq and by OpenAI's
        # reasoning models; others reject it. OpenAI reasoning models also
        # reject any temperature but the default.
        if provider == "groq":
            kwargs["reasoning_effort"] = reasoning or d["reasoning_effort"]
        elif provider == "openai" and model.startswith(_OPENAI_REASONING):
            kwargs.pop("temperature")
            effort = reasoning or d["reasoning_effort"]
            # Reasoning summaries (for the trace file) come only from the
            # Responses API; Chat Completions returns no reasoning text.
            summary = os.environ.get("OPENAI_REASONING_SUMMARY", "auto").strip()
            if summary:
                kwargs["use_responses_api"] = True
                kwargs["reasoning"] = {"effort": effort, "summary": summary}
            else:
                kwargs["reasoning_effort"] = effort
    return init_chat_model(model, model_provider=provider, **kwargs)


def chat_model(role: str) -> BaseChatModel:
    """The primary model for a role (no fallbacks)."""
    return build_model(role, provider_name(role), model_name(role))


def reasoning_text(raw) -> str | None:
    """The model's reasoning, if the provider returned any. Groq gpt-oss and
    Ollama put it in additional_kwargs; OpenAI's Responses API returns
    reasoning summaries as content blocks. OpenAI Chat Completions returns
    none (only a reasoning token count)."""
    if raw is None:
        return None
    parts: list[str] = []
    ak = getattr(raw, "additional_kwargs", None) or {}
    for key in ("reasoning_content", "reasoning"):
        v = ak.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
        elif isinstance(v, dict):
            for s in v.get("summary") or []:
                if isinstance(s, dict) and s.get("text"):
                    parts.append(s["text"].strip())
    content = getattr(raw, "content", None)
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "reasoning":
                for s in block.get("summary") or []:
                    if isinstance(s, dict) and s.get("text"):
                        parts.append(s["text"].strip())
                if isinstance(block.get("reasoning"), str):
                    parts.append(block["reasoning"].strip())
    return "\n\n".join(dict.fromkeys(p for p in parts if p)) or None


def _checked(label: str, out: dict) -> dict:
    """Raise on unparseable output so the next model in the chain is tried;
    otherwise return the parsed result with usage, reasoning and the model
    that answered."""
    if out.get("parsing_error") or out.get("parsed") is None:
        raise ValueError(f"{label} returned unparseable output: {out.get('parsing_error')}")
    raw = out.get("raw")
    usage = getattr(raw, "usage_metadata", None) or {}
    return {
        "parsed": out["parsed"],
        "tokens_in": usage.get("input_tokens", 0),
        "tokens_out": usage.get("output_tokens", 0),
        "reasoning_tokens": (usage.get("output_token_details") or {}).get("reasoning", 0),
        "reasoning": reasoning_text(raw),
        "model": label,
    }


@lru_cache(maxsize=None)
def structured_chain(role: str, schema: type) -> Runnable:
    """Structured-output call for a role, with the fallback chain.

    Each model is asked for `schema` as strict JSON. Any exception (quota,
    timeout, connection refused, unparseable output) moves to the next model.
    The result is {"parsed", "tokens_in", "tokens_out", "model"}.
    """
    runnables = []
    for provider, model in model_chain(role):
        llm = build_model(role, provider, model)
        # strict=True makes Groq constrain decoding to the schema. Without it
        # gpt-oss sometimes echoes the schema wrapper ({"properties": {...}}).
        structured = llm.with_structured_output(schema, method="json_schema", strict=True, include_raw=True)
        runnables.append(structured | RunnableLambda(partial(_checked, f"{provider}:{model}")))
    first, rest = runnables[0], runnables[1:]
    return first.with_fallbacks(rest) if rest else first
