"""Deterministic language helpers (SDS, Language handling).

Output languages are English and Roman Urdu only. A message written in Urdu
script is answered in Roman Urdu.
"""

import re

_URDU_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")

# Roman Urdu function words, with the short chat spellings people type
# ("konsy packages offer kr rahy hn ap"). Left out: words that are also
# English (me, main, to, is, in, do, so, us, den, h).
ROMAN_URDU_FUNCTION_WORDS = frozenset("""
    ka ki ke ko se sy hai hain hy hn hen ho hoga hogi tha thi
    kya kia ky kyun kyon kab kahan kaise kesy kese kitna kitne kitni
    kon kaun konsa konsi konsy kaunsa kaunsi
    mein mn mujhe mjhe muje hum hamein aap ap apka apko
    nahi nhi nai bhi aur ya abhi wala wali waly wale
    kar kr karo kro karein kren raha rahi rahe rahy sakta skta sakte
    chahiye chahye chaiye batao btao bata dein
""".split())


# English function words that are not also Roman Urdu words. Left out on
# purpose: is, to, me, in, do, us, a (all common Roman Urdu), and "please"
# (used in Roman Urdu messages too).
ENGLISH_FUNCTION_WORDS = frozenset(
    "what which who how are was does did you your my we the of for with have has "
    "can could would should will tell about there this that it much many need want".split()
)

# A message is "clearly" one language when it has this many function words of
# that language and none of the other.
CLEAR_MIN_HITS = 2


# Language is stored on the session only from a message this long, so "ok"
# after a Roman Urdu question does not flip the thread to English.
STICKY_MIN_WORDS = 4


def word_count(text: str) -> int:
    return len(re.findall(r"\w+", text))


def has_urdu_script(text: str) -> bool:
    return bool(_URDU_SCRIPT.search(text))


def roman_urdu_hint(text: str) -> bool:
    """True when the message contains Roman Urdu function words."""
    words = re.findall(r"[a-z]+", text.lower())
    return any(w in ROMAN_URDU_FUNCTION_WORDS for w in words)


def clear_language(text: str) -> str | None:
    """'en' or 'ur-roman' when the function words leave no doubt, else None
    (mixed, or too short to tell: the model decides).

    This overrides the model's guess, because a weak fallback model was seen
    calling "what packages are you offering" Roman Urdu."""
    words = re.findall(r"[a-z]+", text.lower())
    ur = sum(w in ROMAN_URDU_FUNCTION_WORDS for w in words)
    en = sum(w in ENGLISH_FUNCTION_WORDS for w in words)
    if en >= CLEAR_MIN_HITS and ur == 0:
        return "en"
    if ur >= CLEAR_MIN_HITS and en == 0:
        return "ur-roman"
    return None
