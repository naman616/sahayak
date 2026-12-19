from datetime import date

import pytest

from profiles import PROFILES, full
from sahayak import matcher, rules, schemes

TODAY = date(2026, 12, 18)


@pytest.mark.parametrize("name,extra,expected", PROFILES, ids=[p[0] for p in PROFILES])
def test_known_answers(name, extra, expected):
    res = matcher.match_all(full(extra), today=TODAY)
    got = {r["scheme_id"] for r in res if r["status"] == "eligible"}
    assert got == expected, f"{name}: extra={got - expected} missing={expected - got}"


@pytest.mark.parametrize("name,extra,expected", PROFILES, ids=[p[0] for p in PROFILES])
def test_unverified_never_eligible(name, extra, expected):
    unverified = {s["id"] for s in schemes.all_active() if not s["verified"]}
    res = matcher.match_all(full(extra), today=TODAY)
    for r in res:
        if r["scheme_id"] in unverified:
            assert r["status"] == "unverified"


def test_empty_profile_decides_nothing():
    res = matcher.match_all({}, today=TODAY)
    assert not [r for r in res if r["status"] == "eligible"]
    assert not [r for r in res if r["status"] == "not_eligible"]


def test_44_schemes_each_with_source_and_rules():
    all_s = schemes.all_active()
    assert len(all_s) == 44
    assert sum(s["level"] == "Maharashtra" for s in all_s) >= 5
    for s in all_s:
        assert s["source_url"].startswith("http") and s["rules"]
        if s["verified"]:
            assert s["last_verified"]
        else:
            assert s["verification_note"].startswith("UNVERIFIED")


def test_every_decision_names_its_rule():
    res = matcher.match_all(full({}), today=TODAY)
    for r in res:
        if r["status"] == "not_eligible":
            assert r["decided_by"] and r["decided_by"] in r["reason"]


def test_rules_only_use_values_the_interview_can_produce():
    """A rule that checks for a value no answer can give (a typo such as 'none' for 'houseless') silently fails everyone."""
    from sahayak import interview
    bad = []

    def walk(sid, c):
        for k in ("all_of", "any_of"):
            for x in c.get(k, []):
                walk(sid, x)
        f = c.get("field")
        spec = interview.FIELDS.get(f)
        if spec and spec["type"] == "choice" and c["op"] in ("eq", "ne", "in", "not_in"):
            vals = c["value"] if isinstance(c["value"], list) else [c["value"]]
            bad.extend((sid, f, v) for v in vals if v not in spec["options"])
        if spec and spec["type"] == "bool" and c["op"] == "eq" and not isinstance(c["value"], bool):
            bad.append((sid, f, c["value"]))
    for s in schemes.all_active():
        for r in s["rules"]:
            walk(s["id"], r["cond"])
    assert not bad, bad


def _satisfy(cond, prof):
    """Fill `prof` with values that make `cond` true (first branch of any_of)."""
    if "all_of" in cond:
        for c in cond["all_of"]:
            _satisfy(c, prof)
    elif "any_of" in cond:
        _satisfy(cond["any_of"][0], prof)
    else:
        f, op, v = cond["field"], cond["op"], cond["value"]
        prof.setdefault("_set", {})
        if op in ("ne", "not_in"):   # pick any answer the interview can produce that is not excluded
            from sahayak import interview
            banned = v if isinstance(v, list) else [v]
            spec = interview.FIELDS.get(f, {})
            pool = list(spec.get("options", {})) if spec.get("type") == "choice" else [not b for b in banned if isinstance(b, bool)]
            v = next(x for x in pool if x not in banned)
            op = "eq"
        val = {"eq": v, "in": v[0] if isinstance(v, list) else v, "ne": None, "not_in": None, "gte": v, "lte": v, "gt": v + 1 if isinstance(v, (int, float)) else v,
               "lt": v - 1 if isinstance(v, (int, float)) else v, "between": v[0] if isinstance(v, list) else v}[op]
        if f == "age":
            from datetime import date
            prof["dob"] = date(2026 - int(val), 1, 1).isoformat() if val is not None else "1990-01-01"
        elif f == "dob":
            prof["dob"] = val
        elif val is not None:
            prof[f] = val


def test_every_scheme_can_be_qualified_for():
    """A person who meets every required rule of a verified scheme must come out 'eligible' (unverified ones 'unverified')."""
    import copy
    for s in schemes.all_active():
        prof = {}
        for r in s["rules"]:
            if r["kind"] == "required":
                _satisfy(r["cond"], prof)
        prof.pop("_set", None)
        prof.setdefault("dob", "1990-01-01")
        res = next(x for x in matcher.match_all(prof, today=TODAY) if x["scheme_id"] == s["id"])
        want = "eligible" if s["verified"] else "unverified"
        assert res["status"] == want, (s["id"], res["status"], [(x["text"], x["result"]) for x in res["rules"] if x["result"] != "pass" and x["kind"] == "required"])


def test_failing_one_required_rule_makes_every_scheme_not_eligible():
    """Break each required rule on its own (when the rule is a single comparison): the scheme must stop being eligible."""
    for s in schemes.all_active():
        if not s["verified"]:
            continue
        prof = {}
        for r in s["rules"]:
            if r["kind"] == "required":
                _satisfy(r["cond"], prof)
        prof.pop("_set", None)
        prof.setdefault("dob", "1990-01-01")
        for r in s["rules"]:
            c = r["cond"]
            if r["kind"] != "required" or "field" not in c or c["field"] in ("age", "dob") or c["op"] not in ("eq",) or not isinstance(c["value"], bool):
                continue
            broken = dict(prof, **{c["field"]: not c["value"]})
            res = next(x for x in matcher.match_all(broken, today=TODAY) if x["scheme_id"] == s["id"])
            assert res["status"] != "eligible", (s["id"], r["text"])
