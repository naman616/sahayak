"""Answers people really type: Maharashtra land units, monthly income, slips of the finger. Wrong numbers here decide wrong eligibility."""
from datetime import date

import pytest

from sahayak.interview import ParseError, parse_answer

TODAY = date(2026, 12, 19)


@pytest.mark.parametrize("text,ha", [("1.2", 1.2), ("3 acre", 1.21), ("२ एकर", 0.81), ("20 गुंठे", 0.2), ("40 guntha", 0.4), ("3 gunthe", 0.03),
                                     ("2 acre 20 guntha", 1.01), ("2 एकर 20 गुंठे", 1.01), ("1.5 hectare", 1.5), ("2 ha", 2.0)])
def test_land_units(text, ha):
    assert parse_answer("land_hectares", text, TODAY) == ha


@pytest.mark.parametrize("field,text", [("land_hectares", "-1"), ("land_hectares", "1e309"), ("land_hectares", "10000"), ("land_hectares", "-2 acre"),
                                        ("annual_family_income", "-100"), ("annual_family_income", "1e309"), ("annual_family_income", "999999999999"),
                                        ("disability_percent", "101"), ("disability_percent", "-1"), ("dob", "-5"), ("dob", "2100-01-01"),
                                        ("dob", "01/01/2100"), ("dob", "31/02/1990"), ("dob", "0"), ("dob", "150")])
def test_slips_are_rejected_not_stored_as_something_else(field, text):
    with pytest.raises(ParseError):
        parse_answer(field, text, TODAY)


@pytest.mark.parametrize("text,rupees", [("90000", 90000), ("1.5 lakh", 150000), ("1,50,000", 150000), ("Rs. 90000/-", 90000), ("३ लाख", 300000),
                                         ("25000 per month", 300000), ("2000 monthly", 24000), ("12000 महिन्याला", 144000), ("8000 दरमहा", 96000)])
def test_income_and_monthly_income(text, rupees):
    assert parse_answer("annual_family_income", text, TODAY) == rupees


@pytest.mark.parametrize("text,iso", [("12/06/1990", "1990-06-12"), ("12-6-90", "1990-06-12"), ("12/6/05", "2005-06-12"), ("12/6/30", "1930-06-12"),
                                      ("1990-06-12", "1990-06-12"), ("35", "1991-12-19"), ("३५ वर्षे", "1991-12-19")])
def test_dates_and_ages(text, iso):
    assert parse_answer("dob", text, TODAY) == iso


@pytest.mark.parametrize("text,val", [("नाही", 0), ("no", 0), ("none", 0), ("नहीं", 0), ("40", 40), ("४० टक्के", 40), ("40%", 40)])
def test_disability_in_three_languages(text, val):
    assert parse_answer("disability_percent", text, TODAY) == val


@pytest.mark.parametrize("text,val", [("ho", True), ("होय", True), ("नको", False), ("नाही", False), ("no no", False)])
def test_yes_no_words(text, val):
    assert parse_answer("owns_agri_land", text, TODAY) is val


def test_an_unclear_yes_no_is_not_guessed():
    for t in ("maybe", "yes, no", ""):
        with pytest.raises(ParseError):
            parse_answer("owns_agri_land", t, TODAY)


def test_a_farmer_with_20_guntha_is_a_small_farmer():
    """The bug this guards: 20 guntha was stored as 20 hectares, so a small farmer looked like a large landholder."""
    from sahayak import interview
    p = interview.apply_answer({}, "land_hectares", "20 गुंठे")
    assert p["land_hectares"] == 0.2
