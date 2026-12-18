"""Task 1.4: spoken number parser for budgets."""

import pytest

from app.numbers import parse_amounts, parse_budget


@pytest.mark.parametrize("text, pkr", [
    # The SDS vocabulary: adha, pauna, sawa, dedh, dhai, hazar, lakh, crore
    ("sawa teen lakh", 325_000),
    ("adha lakh", 50_000),
    ("aadha lakh", 50_000),
    ("pauna lakh", 75_000),
    ("paune do lakh", 175_000),
    ("pone teen lakh", 275_000),
    ("sawa lakh", 125_000),
    ("dedh lakh", 150_000),
    ("dhai lakh", 250_000),
    ("arhai lakh", 250_000),
    ("saade teen lakh", 350_000),
    ("sarhe chaar lakh", 450_000),
    ("pachas hazar", 50_000),
    ("pachas hazaar", 50_000),
    ("teen lakh pachas hazar", 350_000),
    ("teen lakh aur pachas hazar", 350_000),
    ("do lakh pachasi hazar", 285_000),
    ("ek crore", 10_000_000),
    ("sawa crore", 12_500_000),
    ("dedh hazar", 1_500),
    ("das lakh", 1_000_000),
    ("pandrah lakh", 1_500_000),
    # Digits with units, as people type them
    ("3 lakh", 300_000),
    ("3 lac", 300_000),
    ("3 lakhs", 300_000),
    ("3lakh", 300_000),
    ("3.5 lakh", 350_000),
    ("2.85 lakh", 285_000),
    ("sawa 3 lakh", 325_000),
    ("2 lakh 85 hazar", 285_000),
    ("50 hazar", 50_000),
    ("300k", 300_000),
    ("300 thousand", 300_000),
    ("1 crore", 10_000_000),
    # Bare digits
    ("285000", 285_000),
    ("285,000", 285_000),
    ("PKR 285,000", 285_000),
    ("Rs. 3,00,000", 300_000),
    ("rs300000", 300_000),
    # English words
    ("three lakh", 300_000),
    ("two and a half lakh", 250_000),
    ("half a lakh", 50_000),
    ("fifty thousand", 50_000),
    ("twenty five thousand", 25_000),
    # Case and filler words
    ("Sawa Teen LAKH", 325_000),
    ("mere paas sawa teen lakh hain", 325_000),
    ("budget dhai lakh hai", 250_000),
    ("I have 3 lakh rupees", 300_000),
    ("3 lakh tak", 300_000),
])
def test_parse_budget(text, pkr):
    assert parse_budget(text) == pkr


@pytest.mark.parametrize("text, hi", [
    ("3 se 4 lakh", 400_000),
    ("3-4 lakh", 400_000),
    ("3 to 4 lakh", 400_000),
    ("teen ya chaar lakh", 400_000),
    ("between 3 and 4 lakh", 400_000),
    ("3 lakh se 4 lakh", 400_000),
    ("dhai se teen lakh", 300_000),
])
def test_range_budget_is_upper_bound(text, hi):
    assert parse_budget(text) == hi


def test_range_returns_both_ends():
    assert parse_amounts("3 se 4 lakh") == [300_000, 400_000]


@pytest.mark.parametrize("text", [
    None,
    "",
    "budget kam hai",
    "3",  # no unit, too small to be rupees
    "15 log hain",
    "do din ka package",  # "do" with no unit is not a number here
    "mujhe rate bata do",
    "saath mein family hai",  # "saath" = with, not 60
    "lakh",  # unit with no value
])
def test_no_budget(text):
    assert parse_budget(text) is None


def test_other_numbers_in_a_sentence_are_ignored():
    assert parse_budget("hum 4 log hain, 15 din, budget 6 lakh") == 600_000
    assert parse_amounts("hum 4 log hain, 15 din, budget 6 lakh") == [600_000]


def test_several_amounts_listed_in_order():
    assert parse_amounts("economy 285,000 aur premium sawa paanch lakh") == [285_000, 525_000]
