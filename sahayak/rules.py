"""Deterministic eligibility engine. The LLM never calls into the decision, it only reads the result.

A rule is {"id","text","kind":"required"|"advisory","cond":<condition>}.
A condition is a leaf {"field","op","value"} or {"all_of":[...]} / {"any_of":[...]}.
Leaf result: pass / fail / unknown (field missing in the profile). Unknown never silently passes.

Scheme status:
  not_eligible   a required rule failed (even if other facts are missing)
  need_more_info no required rule failed, but some are unknown
  eligible       every required rule passed AND the scheme's rules are verified
  unverified     rules are not verified against an official source: never shown as eligible
"""
from datetime import date

from . import config

PASS, FAIL, UNKNOWN = "pass", "fail", "unknown"

OPS = {
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "in": lambda a, b: a in b,
    "not_in": lambda a, b: a not in b,
    "gte": lambda a, b: a >= b,
    "lte": lambda a, b: a <= b,
    "gt": lambda a, b: a > b,
    "lt": lambda a, b: a < b,
    "between": lambda a, b: b[0] <= a <= b[1],  # inclusive both ends
}


def age_on(dob: date, today: date) -> int:
    """Completed years. Someone who turns 60 tomorrow is still 59 today."""
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _value(profile: dict, field: str, today: date):
    if field == "age":
        d = profile.get("dob")
        if not d:
            return None
        return age_on(date.fromisoformat(d) if isinstance(d, str) else d, today)
    return profile.get(field)


def _eval(cond: dict, profile: dict, today: date):
    """Returns (result, missing_fields, observed)."""
    if "all_of" in cond or "any_of" in cond:
        key = "all_of" if "all_of" in cond else "any_of"
        parts = [_eval(c, profile, today) for c in cond[key]]
        missing = sorted({f for _, m, _ in parts for f in m})
        observed = {k: v for _, _, o in parts for k, v in o.items()}
        results = [r for r, _, _ in parts]
        if key == "all_of":
            res = FAIL if FAIL in results else (UNKNOWN if UNKNOWN in results else PASS)
        else:
            res = PASS if PASS in results else (UNKNOWN if UNKNOWN in results else FAIL)
        return res, (missing if res == UNKNOWN else []), observed
    field = cond["field"]
    v = _value(profile, field, today)
    if v is None:
        return UNKNOWN, [field], {}
    try:
        ok = OPS[cond["op"]](v, cond["value"])
    except TypeError:
        return UNKNOWN, [field], {}
    return (PASS if ok else FAIL), [], {field: v}


def evaluate_scheme(scheme: dict, profile: dict, today: date | None = None) -> dict:
    today = today or config.today()
    out_rules = []
    for r in scheme["rules"]:
        res, missing, observed = _eval(r["cond"], profile, today)
        out_rules.append({"id": r["id"], "text": r["text"], "kind": r.get("kind", "required"),
                          "result": res, "missing": missing, "observed": observed})
    req = [r for r in out_rules if r["kind"] == "required"]
    failed = next((r for r in req if r["result"] == FAIL), None)
    unknown = [r for r in req if r["result"] == UNKNOWN]
    if failed:
        provisional = "not_eligible"
    elif unknown:
        provisional = "need_more_info"
    else:
        provisional = "eligible"
    verified = bool(scheme.get("verified"))
    status = provisional if verified else "unverified"
    missing_fields = sorted({f for r in unknown for f in r["missing"]})
    return {
        "scheme_id": scheme["id"], "name": scheme["name"], "status": status, "provisional": provisional,
        "verified": verified, "decided_by": failed["id"] if failed else None,
        "reason": _reason(status, provisional, failed, unknown, req),
        "rules": out_rules, "missing_fields": missing_fields,
        "rules_version": scheme.get("rules_version", 1), "source_url": scheme.get("source_url"),
        "last_verified": scheme.get("last_verified"), "checked_on": today.isoformat(),
    }


def _fmt(observed: dict) -> str:
    return ", ".join(f"{k} = {v}" for k, v in observed.items()) or "-"


def _reason(status, provisional, failed, unknown, req):
    if status == "unverified":
        return ("These rules are NOT verified against an official source yet, so this scheme is never marked eligible. "
                f"If the rules are right, the outcome would be: {provisional.replace('_', ' ')}.")
    if provisional == "not_eligible":
        return f"Rule {failed['id']} failed: {failed['text']} (what you told us: {_fmt(failed['observed'])})."
    if provisional == "need_more_info":
        return "We still need: " + ", ".join(sorted({f for r in unknown for f in r["missing"]})) + "."
    return f"All {len(req)} rules passed: " + "; ".join(r["text"] for r in req) + "."
