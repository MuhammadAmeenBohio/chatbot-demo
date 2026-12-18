"""Task 1.5: template engine, ten templates wired."""

import re
import shutil

import pytest

from app import respond
from app.core import core
from app.facts import packages
from app.kb import DEFAULT_KB_DIR, KBError, load_kb
from app.language import has_urdu_script
from app.templates import (
    TEMPLATE_IDS, UR_PHRASES, content, hotel_distance, office_hours, parse_templates, render,
)
from tests.fakes import fixed

KB = load_kb()
LANGS = ["en", "ur-roman"]
BANNED = re.compile(
    r"\b(kripya|dhanyavaad|samay|prashn|uttar|mulya|vyakti|sahayata|mahatvapurn|upasthit"
    r"|nivedan|dhanyvad|sujhav|karyalay|sampark)\b", re.I)


def run(lang, kb=KB, text=None, **understood):
    # A budget only counts if it is in the customer's message, so say it.
    text = text or understood.get("budget_text") or "x"
    return core(text, [], lang, kb, understander=fixed(**understood))


@pytest.fixture
def kb_copy(tmp_path):
    dst = tmp_path / "Docs"
    shutil.copytree(DEFAULT_KB_DIR, dst)
    return dst


# --- reading file 08 -------------------------------------------------------------


def test_all_ten_templates_in_both_languages():
    t = parse_templates(KB.style_guide.body)
    for tid in TEMPLATE_IDS:
        assert set(t[tid]) == set(LANGS), tid


def test_each_quoted_line_is_one_reply_line():
    t = parse_templates(KB.style_guide.body)
    assert t["T3"]["en"].splitlines()[1] == "Price: {price} per person"
    assert "" in t["T3"]["en"].splitlines()  # blank '>' line kept as a paragraph break


def test_missing_template_fails_at_load(kb_copy):
    path = kb_copy / "08-roman-urdu-style-guide.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("**English**\n> *{package_name}*", "**Englsh**\n> *{package_name}*"),
                    encoding="utf-8")
    with pytest.raises(KBError, match="T3/en"):
        content(load_kb(kb_copy))


# --- rendering ---------------------------------------------------------------------


def test_for_each_line_repeats_per_item():
    out = render("Header\n{for each: name} - {n}\nFooter", {}, items=[{"name": "A", "n": 1}, {"name": "B", "n": 2}])
    assert out == "Header\nA - 1\nB - 2\nFooter"


def test_if_none_replaces_the_rest():
    tpl = "Fits {budget}:\n\n{name}\n\n{if none: Nothing within {budget}.}"
    assert render(tpl, {"budget": "X", "name": "P"}) == "Fits X:\n\nP"
    assert render(tpl, {"budget": "X"}, none=True) == "Nothing within X."


def test_missing_slot_raises():
    with pytest.raises(KeyError):
        render("{price}", {})


# --- data phrases in Roman Urdu ------------------------------------------------------


def test_every_kb_phrase_has_roman_urdu():
    """Fails when new package data brings a phrase with no Roman Urdu entry."""
    phrases = set()
    for p in packages(KB):
        phrases |= set(p.included)
        for h in (p.makkah_hotel, p.madinah_hotel):
            first, *extras = [x.strip() for x in h.location.split(",")]
            phrases |= set(extras)
            if not re.fullmatch(r"about .+ from Haram", first):
                phrases.add(first)
    assert phrases - set(UR_PHRASES) == set()


@pytest.mark.parametrize("loc, lang, short, out", [
    ("about 900 m from Haram, shuttle service provided", "ur-roman", False, "Haram se taqriban 900 m, shuttle service"),
    ("about 900 m from Haram, shuttle service provided", "en", False, "about 900 m from Haram, shuttle service provided"),
    ("about 1.2 km from Haram, shuttle service provided", "ur-roman", True, "taqriban 1.2 km"),
    ("Haram facing, direct access", "ur-roman", False, "Haram facing, direct access"),
    ("Haram facing, direct access", "en", True, "Haram facing"),
])
def test_hotel_distance(loc, lang, short, out):
    assert hotel_distance(loc, lang, short) == out


def test_office_hours_in_roman_urdu():
    assert office_hours("Monday to Saturday, 10:00 AM to 8:00 PM. Closed Sunday.", "ur-roman") == \
        "Peer se Hafta, 10:00 AM se 8:00 PM. Itwaar band."


def test_unrecognised_office_hours_sent_unchanged():
    assert office_hours("By appointment", "ur-roman") == "By appointment"


# --- each intent through the pipeline ----------------------------------------------------

CASES = [
    (dict(intent="greeting"), "T1"),
    (dict(intent="package_list"), "T2"),
    (dict(intent="package_detail", package_ids=["umrah-economy-14"]), "T3"),
    (dict(intent="package_detail", package_ids=["umrah-premium-12"], field="distance"), "T3"),
    (dict(intent="compare", package_ids=["umrah-economy-14", "umrah-premium-12"]), "T4"),
    (dict(intent="budget_match", budget_text="3 lakh"), "T5"),
    (dict(intent="budget_match", budget_text="1 lakh"), "T5"),
    (dict(intent="documents"), "T6"),
    (dict(intent="package_detail"), "T9"),
    (dict(intent="office_business", reason_code="flight_booking"), "T7"),
    (dict(intent="office_business", reason_code="out_of_data"), "T8"),
    (dict(intent="office_business", reason_code="religious_ruling"), "T10"),
]
KB_NUMBERS = {n.replace(",", "") for d in KB.docs.values() for n in re.findall(r"\d[\d,]*", d.body)}


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("understood, tid", CASES, ids=[f"{c[1]}-{c[0]['intent']}" for c in CASES])
def test_every_template_renders_cleanly(lang, understood, tid):
    s = run(lang, **understood)
    assert s.error is None
    assert s.template_id == tid
    text = s.reply.text
    assert text and "{" not in text and "}" not in text
    assert not has_urdu_script(text)
    if lang == "ur-roman":
        assert not BANNED.search(text)
    # Every number is in the KB, or is the customer's budget echoed back.
    echoed = {str(s.budget_pkr)} if s.budget_pkr else set()
    for n in re.findall(r"\d[\d,]*", text):
        assert n.replace(",", "") in KB_NUMBERS | echoed, n
    # And the guard agrees: authored replies pass every check.
    v = s.validation
    assert (v.numbers_ok, v.script_ok, v.banned_words_ok, v.language_match, v.single_message_ok) == (True,) * 5


def test_language_changes_text_not_template():
    en = run("en", intent="package_detail", package_ids=["umrah-economy-14"])
    ur = run("ur-roman", intent="package_detail", package_ids=["umrah-economy-14"])
    assert en.template_id == ur.template_id == "T3"
    assert "Price: PKR 285,000" in en.reply.text
    assert "Qeemat: PKR 285,000" in ur.reply.text


def test_package_detail_shows_kb_facts():
    s = run("en", intent="package_detail", package_ids=["umrah-premium-12"])
    assert "Swissotel Al Maqam, Haram facing" in s.reply.text
    assert "Haram facing from Haram" not in s.reply.text


def test_compare_two_packages():
    s = run("ur-roman", intent="compare", package_ids=["umrah-economy-14", "umrah-premium-12"])
    assert "Qeemat: PKR 285,000 aur PKR 545,000" in s.reply.text
    assert "Khana: shamil nahi aur teeno waqt ka khana" in s.reply.text


def test_compare_with_one_package_shows_its_card():
    assert run("en", intent="compare", package_ids=["umrah-standard-15"]).template_id == "T3"


def test_clarify_offers_package_list():
    s = run("en", intent="package_detail")
    assert s.template_id == "T9"
    assert [b.kind for b in s.reply.blocks] == ["list"]
    assert len(s.reply.blocks[0].data["items"]) == 5


@pytest.mark.parametrize("budget, name", [
    ("3 lakh", "Economy Umrah"),
    ("sawa chaar lakh", "Standard Umrah"),
    ("dhai lakh", "Land Package, visa and hotel only"),
    ("10 lakh", "Ramadan Last Ashra Special"),
])
def test_budget_picks_highest_priced_package_within_it(budget, name):
    s = run("en", intent="budget_match", budget_text=budget)
    assert f"{name} - PKR" in s.reply.text


def test_budget_echoed_in_digits():
    s = run("ur-roman", intent="budget_match", budget_text="sawa teen lakh")
    assert s.reply.text.startswith("PKR 325,000 ke andar")


def test_budget_below_every_package_names_cheapest():
    s = run("en", intent="budget_match", budget_text="1 lakh")
    assert "No package is available" in s.reply.text and "PKR 165,000" in s.reply.text


def test_budget_question_without_amount_shows_list():
    assert run("en", intent="budget_match", text="budget kam hai").template_id == "T2"


def test_handoff_has_office_details_and_cards():
    s = run("ur-roman", intent="office_business", reason_code="payment_or_refund")
    assert "021-3456 7890" in s.reply.text
    assert "Peer se Hafta" in s.reply.text
    contact, location = s.reply.blocks
    assert contact.data["mobile"] == "0300-1234567"
    assert (location.data["lat"], location.data["lon"]) == (24.8607, 67.0099)


def test_failed_template_degrades_to_office_handoff(monkeypatch):
    def boom(state, c):
        raise KeyError("slot")
    monkeypatch.setattr(respond, "_choose", boom)
    s = run("en", intent="greeting")
    assert s.answered_by == "handoff" and s.template_id == "T7"
    assert s.error == "template: KeyError"
    assert "021-3456 7890" in s.reply.text


def test_price_edit_in_docs_shows_without_code_change(kb_copy):
    path = kb_copy / "01-packages.md"
    path.write_text(path.read_text(encoding="utf-8").replace("PKR 285,000", "PKR 295,000"), encoding="utf-8")
    s = run("en", kb=load_kb(kb_copy), intent="package_detail", package_ids=["umrah-economy-14"])
    assert "Price: PKR 295,000" in s.reply.text
