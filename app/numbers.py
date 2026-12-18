"""Spoken and written budget amounts -> PKR integers (task 1.4).

Deterministic, no model. Handles the closed vocabulary customers use for
money in Roman Urdu and English:

    sawa teen lakh -> 325,000      dhai lakh -> 250,000
    paune do lakh  -> 175,000      teen lakh pachas hazar -> 350,000
    3.5 lac        -> 350,000      Rs. 3,00,000 -> 300,000
    3 se 4 lakh    -> [300,000, 400,000]  (budget = upper bound)

Word numbers count only when a unit follows (hazar, lakh, crore...), so
"do" (give) or "saath" (with) in ordinary text are not read as money. Bare
digits count only from 1,000 up, so "15 log" or "4 din" are ignored.
"""

import re

UNITS = {
    **dict.fromkeys(["hazar", "hazaar", "hazaar", "hajar", "hzar", "hazr", "thousand", "k"], 1_000),
    **dict.fromkeys(["lakh", "lakhs", "lac", "lacs", "laakh", "lack", "lakhh"], 100_000),
    **dict.fromkeys(["million", "millions"], 1_000_000),
    **dict.fromkeys(["crore", "crores", "karor", "karod", "carore", "cr"], 10_000_000),
}

# Before a number: sawa teen = 3.25, saade teen = 3.5, paune teen = 2.75
MODIFIERS = {
    **dict.fromkeys(["sawa", "sava", "swa"], 0.25),
    **dict.fromkeys(["saade", "sade", "sadhe", "sarhe", "saare", "sare", "saarhe"], 0.5),
    **dict.fromkeys(["paune", "pone", "pauna", "pona", "paun"], -0.25),
}

# On their own, before a unit: dedh lakh = 1.5 lakh, pauna lakh = 0.75 lakh
FRACTIONS = {
    **dict.fromkeys(["sawa", "sava", "swa"], 1.25),
    **dict.fromkeys(["pauna", "pona", "paune", "pone"], 0.75),
    **dict.fromkeys(["adha", "aadha", "adhe", "aadhe", "aadhi", "adhi", "half"], 0.5),
    **dict.fromkeys(["dedh", "deedh", "derh", "dirh", "dhed", "dairh"], 1.5),
    **dict.fromkeys(["dhai", "dhaai", "dhaee", "dhayi", "arhai", "arhaai", "adhai", "arhaee"], 2.5),
}

NUMBER_WORDS = {
    # Roman Urdu
    **dict.fromkeys(["ek", "aik", "ik"], 1), "do": 2, **dict.fromkeys(["teen", "tin"], 3),
    **dict.fromkeys(["char", "chaar"], 4), **dict.fromkeys(["panch", "paanch", "panj"], 5),
    **dict.fromkeys(["chhe", "chhay", "chay", "che", "chheh"], 6), **dict.fromkeys(["saat", "sat"], 7),
    **dict.fromkeys(["aath", "ath"], 8), "nau": 9, **dict.fromkeys(["das", "dus"], 10),
    **dict.fromkeys(["gyarah", "gyara", "giyara"], 11), **dict.fromkeys(["barah", "bara"], 12),
    "terah": 13, **dict.fromkeys(["chaudah", "chouda", "chaudha"], 14),
    **dict.fromkeys(["pandrah", "pandra", "pundra"], 15), **dict.fromkeys(["solah", "sola"], 16),
    **dict.fromkeys(["satrah", "satra"], 17), **dict.fromkeys(["atharah", "athara"], 18),
    **dict.fromkeys(["unnees", "unees"], 19), "bees": 20, **dict.fromkeys(["pachees", "pachis"], 25),
    "tees": 30, **dict.fromkeys(["paintees", "pentees"], 35), **dict.fromkeys(["chalees", "chaalis", "chalis"], 40),
    **dict.fromkeys(["paintalees", "pentalis"], 45), **dict.fromkeys(["pachas", "pachaas", "pachaas"], 50),
    "pachpan": 55, **dict.fromkeys(["saath", "sath"], 60), **dict.fromkeys(["painsath", "pensath"], 65),
    **dict.fromkeys(["sattar", "sattur"], 70), **dict.fromkeys(["pachattar", "pachhattar"], 75),
    **dict.fromkeys(["assi", "assee"], 80), **dict.fromkeys(["pachasi", "pachaasi"], 85),
    **dict.fromkeys(["nabbe", "navve", "nawway"], 90), "pachanve": 95,
    # English
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90,
}

HUNDRED = {"sau", "hundred"}  # not "so": too common an English word

# "3 se 4 lakh", "3-4 lakh", "between 3 and 4 lakh", "teen ya chaar lakh"
RANGE_WORDS = {"se", "sy", "say", "to", "-", "ya", "or", "and", "aur"}

MIN_BARE_DIGITS = 1_000

_TOKEN = re.compile(r"\d+(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?|[a-z]+|-")
_DIGIT_LETTER = re.compile(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(_DIGIT_LETTER.sub(" ", text.lower()))


def _is_digit(tok: str) -> bool:
    return tok[0].isdigit()


def _starts_number(tok: str) -> bool:
    return _is_digit(tok) or tok in NUMBER_WORDS


def _base(toks: list[str], i: int) -> tuple[float, int]:
    """A plain number at i: digits, or number words like 'twenty five', 'teen sau'."""
    t = toks[i]
    if _is_digit(t):
        return float(t.replace(",", "")), i + 1
    v, j = float(NUMBER_WORDS[t]), i + 1
    if v >= 20 and v % 10 == 0 and j < len(toks) and NUMBER_WORDS.get(toks[j], 10) < 10:
        v, j = v + NUMBER_WORDS[toks[j]], j + 1
    if j < len(toks) and toks[j] in HUNDRED:  # "three hundred thousand"
        v, j = v * 100, j + 1
    return v, j


def _value(toks: list[str], i: int) -> tuple[float, int, bool] | None:
    """A number at i, with any fraction words. Returns (value, next index, is_digits)."""
    n, t = len(toks), toks[i]
    if t in MODIFIERS and i + 1 < n and _starts_number(toks[i + 1]):
        v, j = _base(toks, i + 1)
        return v + MODIFIERS[t], j, _is_digit(toks[i + 1])
    if t in FRACTIONS:
        j = i + 1
        if j + 1 < n and toks[j] == "a" and toks[j + 1] in UNITS:  # "half a lakh"
            j += 1
        return FRACTIONS[t], j, False
    if not _starts_number(t):
        return None
    v, j = _base(toks, i)
    # "two and a half lakh", "do aur adha" are rare but cheap to support
    if toks[j:j + 3] == ["and", "a", "half"]:
        v, j = v + 0.5, j + 3
    elif toks[j:j + 2] in (["and", "half"], ["aur", "adha"]):
        v, j = v + 0.5, j + 2
    return v, j, _is_digit(t)


def _unit_at(toks: list[str], j: int) -> int | None:
    return UNITS.get(toks[j]) if j < len(toks) else None


def parse_amounts(text: str | None) -> list[int]:
    """Every money amount in text, in order, as whole rupees.

    A range ("3 se 4 lakh") yields both ends.
    """
    if not text:
        return []
    toks = _tokens(text)
    out: list[int] = []
    i = 0
    while i < len(toks):
        found = _value(toks, i)
        if found is None:
            i += 1
            continue
        v, j, digits = found

        unit = _unit_at(toks, j)
        if unit:
            # Groups with falling units add up: "teen lakh (aur) pachas hazar"
            total, last, j = v * unit, unit, j + 1
            while j < len(toks):
                k = j + 1 if toks[j] in ("aur", "and") else j
                nxt = _value(toks, k) if k < len(toks) else None
                u = nxt and _unit_at(toks, nxt[1])
                if not u or u >= last:
                    break
                total, last, j = total + nxt[0] * u, u, nxt[1] + 1
            out.append(round(total))
            i = j
            continue

        # "3 se 4 lakh": the unit after the second number applies to the first.
        if j < len(toks) and toks[j] in RANGE_WORDS and not (digits and v >= MIN_BARE_DIGITS):
            nxt = _value(toks, j + 1) if j + 1 < len(toks) else None
            u = nxt and _unit_at(toks, nxt[1])
            if u:
                out.append(round(v * u))
                i = j + 1  # the second number is read on the next pass
                continue

        if digits and v >= MIN_BARE_DIGITS:
            out.append(round(v))
        i = j
    return out


def parse_budget(text: str | None) -> int | None:
    """The customer's budget in PKR: the largest amount mentioned, or None."""
    amounts = parse_amounts(text)
    return max(amounts) if amounts else None
