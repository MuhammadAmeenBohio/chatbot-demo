"""Template engine (task 1.5).

Templates are read from Docs/08-roman-urdu-style-guide.md, so the agency's
reviewed wording is used as written and a template edit needs no deployment.
Slots are filled from app.facts (documents 01 and 07). The model never writes
a template reply, so every number in one comes from the knowledge base or is
the customer's own budget echoed back.

Template syntax (documented in file 08):
    {slot}                 replaced from the slot values
    {for each: slot} ...   at the start of a line: repeated once per item
    {if none: text}        sent instead of everything else when nothing matched
"""

import logging
import re

from pydantic import BaseModel

from app.facts import Office, Package, office, packages
from app.kb import KBError, KnowledgeBase
from app.state import Language

log = logging.getLogger(__name__)

TEMPLATE_IDS = [f"T{i}" for i in range(1, 12)]
_LANG_LABELS = {"Roman Urdu": "ur-roman", "English": "en"}

# --- reading templates from file 08 ------------------------------------------

_TEMPLATE_SECTION = re.compile(r"^## (T\d+)\b[^\n]*\n(.*?)(?=^## |^---|\Z)", re.M | re.S)
_LANG_BLOCK = re.compile(r"^\*\*(Roman Urdu|English)\*\*\n((?:>.*(?:\n|$))+)", re.M)


def parse_templates(style_guide_body: str) -> dict[str, dict[str, str]]:
    """template id -> language -> text. Each `>` line is one reply line."""
    out: dict[str, dict[str, str]] = {}
    for tid, body in _TEMPLATE_SECTION.findall(style_guide_body):
        for label, block in _LANG_BLOCK.findall(body):
            lines = [re.sub(r"^> ?", "", ln) for ln in block.rstrip("\n").split("\n")]
            out.setdefault(tid, {})[_LANG_LABELS[label]] = "\n".join(lines).strip()
    return out


# --- Roman Urdu for data phrases ----------------------------------------------
# Documents 01-07 are English. Phrases a template slot carries into a Roman
# Urdu reply are mapped here. Engineer drafts: reviewed with the templates
# (task 1.10) and later moved into the glossary in file 08 (task 0.4).
# test_templates checks every phrase in the current KB has an entry, so new
# package data that needs one fails a test instead of leaking English.

UR_PHRASES = {
    # included items
    "Umrah visa": "Umrah visa",
    "return airfare on economy class": "economy class return ticket",
    "return airfare": "return ticket",
    "hotel stay": "hotel mein qiyam",
    "airport and intercity transfers": "airport aur intercity transfers",
    "air conditioned transfers": "AC transfers",
    "private transfers": "private transfers",
    "transfers": "transfers",
    "Ziyarat in both cities": "dono shehron mein Ziyarat",
    "guided Ziyarat in both cities": "dono shehron mein guide ke saath Ziyarat",
    "daily breakfast": "roz ka nashta",
    "full board meals": "teeno waqt ka khana",
    "Sehri and Iftar": "Sehri aur Iftar",
    # hotel location parts
    "shuttle service provided": "shuttle service",
    "walking distance": "paidal faasla",
    "direct access": "direct access",
    "Haram facing": "Haram facing",
    "Haram view": "Haram view",
}

_DAYS_UR = {
    "Monday": "Peer", "Tuesday": "Mangal", "Wednesday": "Budh", "Thursday": "Jumeraat",
    "Friday": "Juma", "Saturday": "Hafta", "Sunday": "Itwaar",
}

_MEAL_WORDS = re.compile(r"breakfast|meal|board|lunch|dinner|sehri|iftar", re.I)
_DISTANCE = re.compile(r"about (.+?) from Haram")


def phrase(text: str, lang: Language) -> str:
    if lang == "en":
        return text
    if text not in UR_PHRASES:
        log.warning("no Roman Urdu for data phrase %r; sent in English", text)
    return UR_PHRASES.get(text, text)


def hotel_distance(location: str, lang: Language, short: bool = False) -> str:
    """'about 900 m from Haram, shuttle service provided' ->
    en: same; ur: 'Haram se taqriban 900 m, shuttle service'.
    short (for comparisons): 'about 900 m' / 'taqriban 900 m' / 'Haram facing'."""
    first, *extras = [p.strip() for p in location.split(",")]
    m = _DISTANCE.fullmatch(first)
    if m:
        d = m.group(1)
        if short:
            return f"about {d}" if lang == "en" else f"taqriban {d}"
        head = first if lang == "en" else f"Haram se taqriban {d}"
    else:
        head = phrase(first, lang)
    if short:
        return head
    return ", ".join([head] + [phrase(e, lang) for e in extras])


def office_hours(hours: str, lang: Language) -> str:
    """'Monday to Saturday, 10:00 AM to 8:00 PM. Closed Sunday.' ->
    ur: 'Peer se Hafta, 10:00 AM se 8:00 PM. Itwaar band.'"""
    if lang == "en":
        return hours
    m = re.fullmatch(r"(\w+) to (\w+), (.+?) to (.+?)\.(?: Closed (\w+)\.)?", hours.strip())
    if not m or any(d and d not in _DAYS_UR for d in (m.group(1), m.group(2), m.group(5))):
        log.warning("office hours not in the expected format; sent in English")
        return hours
    d1, d2, t1, t2, closed = m.groups()
    out = f"{_DAYS_UR[d1]} se {_DAYS_UR[d2]}, {t1} se {t2}."
    return out + (f" {_DAYS_UR[closed]} band." if closed else "")


def price(pkr: int) -> str:
    return f"PKR {pkr:,}"


def meals(p: Package, lang: Language) -> str:
    found = [i for i in p.included if _MEAL_WORDS.search(i)]
    if not found:
        return "Not included" if lang == "en" else "shamil nahi"
    return ", ".join(phrase(i, lang) for i in found)


# --- content bundle, cached per KB version --------------------------------------


class Content(BaseModel):
    templates: dict[str, dict[str, str]]
    packages: list[Package]
    office: Office

    def package(self, pid: str) -> Package | None:
        return next((p for p in self.packages if p.id == pid), None)


_CACHE: dict[str, Content] = {}


def content(kb: KnowledgeBase) -> Content:
    """Templates, packages and office details for this KB version. Raises
    KBError if any template or fact is missing, so a bad edit is caught when
    the KB is loaded (call this at startup), not when a customer hits it."""
    if kb.version in _CACHE:
        return _CACHE[kb.version]
    templates = parse_templates(kb.style_guide.body) if "roman-urdu-style" in kb.docs else {}
    missing = [f"{t}/{lang}" for t in TEMPLATE_IDS for lang in ("en", "ur-roman")
               if lang not in templates.get(t, {})]
    if missing:
        raise KBError(f"style guide: templates missing: {', '.join(missing)}")
    pk = packages(kb)
    if not pk:
        raise KBError("packages: no packages found")
    c = Content(templates=templates, packages=pk, office=office(kb))
    _CACHE[kb.version] = c
    return c


# --- rendering -------------------------------------------------------------------

_SLOT = re.compile(r"\{(\w+)\}")
_IF_NONE = re.compile(r"\{if none:\s*(.*?)\}\s*$", re.S)
_FOR_EACH = re.compile(r"^\{for each:\s*(\w+)\}")


def _fill(text: str, slots: dict) -> str:
    def sub(m: re.Match) -> str:
        if m.group(1) not in slots:
            raise KeyError(f"template slot {{{m.group(1)}}} has no value")
        return str(slots[m.group(1)])

    return _SLOT.sub(sub, text)


def render(text: str, slots: dict, items: list[dict] | None = None, none: bool = False) -> str:
    """Fill one template. `items` feeds `{for each: ...}` lines; `none` selects
    the `{if none: ...}` text."""
    m = _IF_NONE.search(text)
    if m:
        text = m.group(1) if none else text[: m.start()]
    elif none:
        raise KeyError("template has no {if none: ...} text")

    lines: list[str] = []
    for line in text.split("\n"):
        fe = _FOR_EACH.match(line)
        if fe:
            body = "{" + fe.group(1) + "}" + line[fe.end():]
            lines += [_fill(body, slots | item) for item in (items or [])]
        else:
            lines.append(_fill(line, slots))
    out = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", out)


# --- slot values ---------------------------------------------------------------------


def package_slots(p: Package, lang: Language) -> dict:
    return {
        "package_name": p.name,
        "price": price(p.price_pkr),
        "nights": p.nights,
        "makkah_nights": p.makkah_nights,
        "madinah_nights": p.madinah_nights,
        "room_basis": p.room_basis,
        "makkah_hotel": p.makkah_hotel.name,
        "makkah_distance": hotel_distance(p.makkah_hotel.location, lang),
        "madinah_hotel": p.madinah_hotel.name,
        "madinah_distance": hotel_distance(p.madinah_hotel.location, lang),
        "includes": ", ".join(phrase(i, lang) for i in p.included),
    }


def office_slots(o: Office, lang: Language) -> dict:
    return {
        "agency_name": o.agency_name,
        "ptcl": o.ptcl,
        "office_address": o.address,
        "office_hours": office_hours(o.hours, lang),
    }


def compare_slots(a: Package, b: Package, lang: Language) -> dict:
    return {
        "package_a": a.name, "package_b": b.name,
        "price_a": price(a.price_pkr), "price_b": price(b.price_pkr),
        "room_basis_a": a.room_basis, "room_basis_b": b.room_basis,
        "distance_a": hotel_distance(a.makkah_hotel.location, lang, short=True),
        "distance_b": hotel_distance(b.makkah_hotel.location, lang, short=True),
        "meals_a": meals(a, lang), "meals_b": meals(b, lang),
    }


def best_fit(pkgs: list[Package], budget_pkr: int) -> Package | None:
    """The highest priced package within the budget: the most the customer
    gets for what they said they can spend."""
    fits = [p for p in pkgs if p.price_pkr <= budget_pkr]
    return max(fits, key=lambda p: p.price_pkr) if fits else None
