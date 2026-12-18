"""Guard stage (task 1.7): checks every reply before it is sent.

Checks (wbs.md, guard checklist):
- numbers: every number traces to documents 01-07 or to the customer's own
  messages (including budgets in words: "3 lakh" allows 300,000)
- script: Latin only. Allowlist, not blocklist: any letter, mark or digit
  from another script fails (Arabic/Urdu, Devanagari, Gurmukhi, CJK...)
- banned words: the Hindi-register list in file 08, on Roman Urdu replies
- language: the reply is in state.language
- single message: one non-empty reply within WhatsApp's 4,096 characters

Every reply is checked and the result logged. Only generated replies are
enforced: a failure sends the draft back for one regeneration with the
reason, and a second failure sends the out-of-data handoff (T8). Template
and handoff replies are authored text; a failure there is logged for review,
not blocked (tests keep them clean).
"""

import logging
import re
import unicodedata

from langgraph.runtime import Runtime

from app.kb import KnowledgeBase
from app.language import ROMAN_URDU_FUNCTION_WORDS, word_count
from app.numbers import parse_amounts
from app.respond import handoff
from app.state import Language, TurnState, Validation

log = logging.getLogger(__name__)

MAX_GENERATION_ATTEMPTS = 2  # first draft + one regeneration
WHATSAPP_MAX_CHARS = 4096

# --- numbers ------------------------------------------------------------------

_NUM = re.compile(r"\d+(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_WORD_NUMBERS = {
    w: str(i) for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split())
}


def _norm(n: str) -> str:
    n = n.replace(",", "")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    return n.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    """Digits as written ('285,000' -> '285000'), plus amounts in words
    ('teen lakh' -> '300000')."""
    found = {_norm(n) for n in _NUM.findall(text)}
    found |= {str(a) for a in parse_amounts(text)}
    return found


def allowed_numbers(kb: KnowledgeBase, customer_texts: list[str]) -> set[str]:
    allowed: set[str] = set()
    for d in kb.fact_docs:
        allowed |= numbers_in(d.body)
        allowed |= {v for w, v in _WORD_NUMBERS.items() if re.search(rf"\b{w}\b", d.body, re.I)}
    for t in customer_texts:
        allowed |= numbers_in(t)
    return allowed


# --- script --------------------------------------------------------------------


def foreign_script_chars(text: str) -> list[str]:
    """Letters, marks and digits that are not Latin / ASCII. Emoji, symbols and
    punctuation are fine."""
    bad = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "Nd" and not ch.isascii():
            bad.append(ch)
        elif cat[0] in "LM" and not ch.isascii():
            name = unicodedata.name(ch, "")
            if not (name.startswith("LATIN") or name.startswith("COMBINING")):
                bad.append(ch)
    return bad


# --- banned words ----------------------------------------------------------------

_BANNED_BLOCK = re.compile(r"^## Banned words\n.*?```\n(.*?)```", re.M | re.S)
_BANNED_CACHE: dict[str, frozenset[str]] = {}


def banned_words(kb: KnowledgeBase) -> frozenset[str]:
    if kb.version not in _BANNED_CACHE:
        m = _BANNED_BLOCK.search(kb.style_guide.body) if "roman-urdu-style" in kb.docs else None
        words = re.findall(r"[a-z]+", m.group(1).lower()) if m else []
        if not words:
            log.warning("no banned word list found in the style guide")
        _BANNED_CACHE[kb.version] = frozenset(words)
    return _BANNED_CACHE[kb.version]


def banned_in(text: str, banned: frozenset[str]) -> list[str]:
    return sorted({w for w in re.findall(r"[a-z]+", text.lower()) if w in banned})


# --- language ---------------------------------------------------------------------


def language_ok(text: str, lang: Language) -> bool:
    """Function-word check. Roman Urdu replies of 4+ words must contain Urdu
    function words; English replies may contain at most one (a hotel or place
    name can)."""
    hits = sum(1 for w in re.findall(r"[a-z]+", text.lower()) if w in ROMAN_URDU_FUNCTION_WORDS)
    if lang == "ur-roman":
        return hits > 0 or word_count(text) < 4
    return hits <= 1


# --- the stage ---------------------------------------------------------------------


def check(state: TurnState, kb: KnowledgeBase) -> tuple[Validation, list[str]]:
    """Run every check on state.reply. Returns the result and, for a
    regeneration, what went wrong (no customer content in it)."""
    text = state.reply.text if state.reply else ""
    lang: Language = state.language or "en"
    problems: list[str] = []

    customer = [state.text] + [t.text for t in state.history if t.role == "user"]
    unknown = sorted(numbers_in(text) - allowed_numbers(kb, customer), key=lambda n: (len(n), n))
    if unknown:
        problems.append(f"these numbers are not in the documents: {', '.join(unknown)}")

    foreign = foreign_script_chars(text)
    if foreign:
        problems.append("it contains non-Latin script; write only in Latin letters")

    banned = banned_in(text, banned_words(kb)) if lang == "ur-roman" else []
    if banned:
        problems.append(f"it uses banned Hindi words: {', '.join(banned)}")

    lang_ok = language_ok(text, lang)
    if not lang_ok:
        problems.append(f"it is not written in {'Roman Urdu' if lang == 'ur-roman' else 'English'}")

    single = bool(text.strip()) and len(text) <= WHATSAPP_MAX_CHARS
    if not single:
        problems.append("it must be one message under 4,096 characters")

    v = Validation(
        numbers_ok=not unknown,
        script_ok=not foreign,
        banned_words_ok=not banned,
        language_match=lang_ok,
        single_message_ok=single,
        attempts=state.validation.attempts + (1 if state.answered_by == "generation" else 0),
    )
    return v, problems


def guard(state: TurnState, runtime: Runtime) -> dict:
    if state.reply is None:
        return {}
    kb = runtime.context.kb
    v, problems = check(state, kb)

    def traced(action: str) -> list[dict]:
        checks = v.model_dump()
        checks.pop("attempts")
        return state.trace + [{
            "stage": "guard",
            "checked": f"{state.answered_by} {state.template_id or ''}".strip(),
            "reply": state.reply.text,
            "checks": checks,
            "problems": problems,
            "action": action,
        }]

    if not problems:
        return {"validation": v, "guard_feedback": None, "trace": traced("pass")}

    if state.answered_by != "generation":
        log.warning("guard: %s reply %s failed: %s", state.answered_by, state.template_id, "; ".join(problems))
        return {"validation": v, "guard_feedback": None, "trace": traced("logged (authored text is not blocked)")}

    if v.attempts < MAX_GENERATION_ATTEMPTS:
        log.info("guard: regenerating: %s", "; ".join(problems))
        return {"validation": v, "guard_feedback": "; ".join(problems), "trace": traced("regenerate")}

    log.warning("guard: regeneration failed again, sending T8: %s", "; ".join(problems))
    fallback = handoff(state.model_copy(update={"out_of_scope_reason": "out_of_data"}), runtime)
    return fallback | {"validation": v, "guard_feedback": None, "sources": [], "guard_fallback": True,
                       "trace": traced("fallback to T8")}


def after_guard(state: TurnState) -> str:
    """Back to generation once if the generated draft failed, else done."""
    return "generate" if state.guard_feedback else "end"
