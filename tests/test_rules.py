from datetime import date

from sahayak import rules


def S(cond, verified=True, kind="required"):
    return {"id": "x", "name": "x", "verified": verified, "rules": [{"id": "R1", "text": "t", "kind": kind, "cond": cond}]}


T = date(2026, 12, 18)


def test_age_completed_years():
    assert rules.age_on(date(1966, 12, 18), T) == 60
    assert rules.age_on(date(1966, 12, 19), T) == 59   # one day short
    assert rules.age_on(date(2024, 2, 29), date(2025, 2, 28)) == 0
    assert rules.age_on(date(2024, 2, 29), date(2025, 3, 1)) == 1


def test_boundary_ops_are_inclusive_where_stated():
    ev = lambda c, p: rules.evaluate_scheme(S(c), p, T)["status"]
    assert ev({"field": "annual_family_income", "op": "lte", "value": 800000}, {"annual_family_income": 800000}) == "eligible"
    assert ev({"field": "annual_family_income", "op": "lte", "value": 800000}, {"annual_family_income": 800001}) == "not_eligible"
    assert ev({"field": "age", "op": "between", "value": [18, 40]}, {"dob": "1986-12-18"}) == "eligible"      # exactly 40
    assert ev({"field": "age", "op": "between", "value": [18, 40]}, {"dob": "1985-12-18"}) == "not_eligible"  # 41
    assert ev({"field": "age", "op": "between", "value": [18, 40]}, {"dob": "2008-12-18"}) == "eligible"      # exactly 18
    assert ev({"field": "age", "op": "between", "value": [18, 40]}, {"dob": "2008-12-19"}) == "not_eligible"  # 17y364d
    assert ev({"field": "land_hectares", "op": "lte", "value": 2}, {"land_hectares": 2.01}) == "not_eligible"


def test_unknown_is_not_a_pass():
    r = rules.evaluate_scheme(S({"field": "bpl", "op": "eq", "value": True}), {}, T)
    assert r["status"] == "need_more_info" and r["missing_fields"] == ["bpl"]


def test_fail_beats_unknown():
    s = {"id": "x", "name": "x", "verified": True, "rules": [
        {"id": "R1", "text": "a", "cond": {"field": "bpl", "op": "eq", "value": True}},
        {"id": "R2", "text": "b", "cond": {"field": "gender", "op": "eq", "value": "female"}}]}
    r = rules.evaluate_scheme(s, {"gender": "male"}, T)
    assert r["status"] == "not_eligible" and r["decided_by"] == "R2"


def test_any_all_semantics():
    a = {"any_of": [{"field": "a", "op": "eq", "value": 1}, {"field": "b", "op": "eq", "value": 1}]}
    assert rules.evaluate_scheme(S(a), {"a": 1}, T)["status"] == "eligible"          # one pass is enough, other unknown
    assert rules.evaluate_scheme(S(a), {"a": 0}, T)["status"] == "need_more_info"
    assert rules.evaluate_scheme(S(a), {"a": 0, "b": 0}, T)["status"] == "not_eligible"
    b = {"all_of": [{"field": "a", "op": "eq", "value": 1}, {"field": "b", "op": "eq", "value": 1}]}
    assert rules.evaluate_scheme(S(b), {"a": 0}, T)["status"] == "not_eligible"
    assert rules.evaluate_scheme(S(b), {"a": 1}, T)["status"] == "need_more_info"


def test_unverified_scheme_is_never_eligible():
    r = rules.evaluate_scheme(S({"field": "a", "op": "eq", "value": 1}, verified=False), {"a": 1}, T)
    assert r["status"] == "unverified" and r["provisional"] == "eligible"


def test_advisory_rules_do_not_decide():
    s = S({"field": "a", "op": "eq", "value": 1}, kind="advisory")
    s["rules"].append({"id": "R2", "text": "t", "cond": {"field": "b", "op": "eq", "value": 1}})
    assert rules.evaluate_scheme(s, {"b": 1}, T)["status"] == "eligible"


def test_type_mismatch_is_unknown_not_crash():
    assert rules.evaluate_scheme(S({"field": "a", "op": "gte", "value": 5}), {"a": "abc"}, T)["status"] == "need_more_info"
