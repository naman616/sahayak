"""Glue for the in-browser demo (docs/demo). JSON in, JSON out.

The demo runs this very engine (rules, interview, matching, where-to-go) inside the visitor's browser through Pyodide, with
SAHAYAK_STATIC=1 so the built-in schemes are used and no database is needed. Nothing is stored or sent anywhere. There is no
logic here beyond shaping results for the screen: every decision comes from the same code as the app.
"""
import json
from datetime import date

from . import documents, interview, matcher, places, schemes

NO_DOCS: set = set()   # the demo has no uploaded papers


def _p(profile_json: str) -> dict:
    return json.loads(profile_json or "{}")


def _label(v, lang):
    if isinstance(v, bool):
        return {"en": ("Yes", "No"), "mr": ("होय", "नाही"), "hi": ("हाँ", "नहीं")}[lang][0 if v else 1]
    return v


def next_question(profile_json: str, lang: str, force: str = "") -> str:
    """The next question to show (or the one the person chose to change)."""
    p = _p(profile_json)
    f = force or interview.next_field(p, NO_DOCS)
    if not f:
        return json.dumps({"done": True, "basics": all(b in p for b in interview.BASICS)})
    spec = interview.FIELDS[f]
    out = {"done": False, "field": f, "type": spec["type"], "question": interview.question(f, lang),
           "basics": all(b in p for b in interview.BASICS),
           "options": [{"value": v, "label": interview.choice_label(v, lang)} for v in spec.get("options", {})]}
    if f == "district" and p.get("state") == "Maharashtra":
        out["districts"] = interview.mh_district_choices()
    return json.dumps(out, ensure_ascii=False)


def answer(profile_json: str, field: str, text: str) -> str:
    """Apply one answer. Returns the new profile, or ok=false if the answer could not be understood."""
    p = _p(profile_json)
    if field not in interview.FIELDS or not str(text).strip():
        return json.dumps({"ok": False})
    try:
        p = interview.apply_answer(p, field, text)
    except interview.ParseError:
        return json.dumps({"ok": False})
    return json.dumps({"ok": True, "profile": p}, ensure_ascii=False)


def reopen(profile_json: str, field: str) -> str:
    return json.dumps(interview.reopen(_p(profile_json), field), ensure_ascii=False)


def answers(profile_json: str, lang: str) -> str:
    rows = []
    for k, v in _p(profile_json).items():
        spec = interview.FIELDS.get(k)
        if not spec:
            continue
        q = interview.question(k, lang)
        shown = interview.choice_label(v, lang) if spec["type"] == "choice" else _label(v, lang)
        rows.append({"field": k, "q": q if len(q) < 90 else q[:87] + "...", "value": str(shown)})
    return json.dumps(rows, ensure_ascii=False)


def results(profile_json: str, lang: str) -> str:
    """Every scheme with its status, the rule behind it, the papers, and where to go. Same engine as the app."""
    p = _p(profile_json)
    res = matcher.match_all(p, NO_DOCS)
    names = {r["scheme_id"]: r["name"] for r in res}
    out = []
    for r in res:
        s = schemes.get(r["scheme_id"])
        out.append({
            "id": r["scheme_id"], "name": r["name"], "status": r["status"], "rank": r.get("rank"), "level": r["level"], "group": r["group"],
            "summary": r["summary"], "benefit": r["benefit"]["text"], "reason": r["reason"], "effort": r["effort"],
            "deadline": r["deadline"]["text"], "verified": r["verified"], "last_verified": r["last_verified"], "source_url": r["source_url"],
            "note": r["verification_note"], "apply_url": r["apply"]["url"], "apply_note": r["apply"]["note"], "apply_mode": r["apply"]["mode"],
            "rules": [{"text": x["text"], "result": x["result"], "kind": x["kind"]} for x in r["rules"]],
            "papers": [documents.label(d) for d in r["docs_required"]],
            "steps": places.apply_steps(s, NO_DOCS, documents.label, lang),
            "offices": places.where_to_go(r["scheme_id"], p.get("district"), p.get("taluka"), lang)})
    conflicts = [{"a": names[x["a"]], "b": names[x["b"]], "reason": x["reason"]} for x in matcher.find_conflicts(res)]
    where = " ".join(x for x in (p.get("taluka") if p.get("taluka") != "-" else "", p.get("district") or "") if x)
    return json.dumps({"schemes": out, "conflicts": conflicts, "where": where, "checked": date.today().isoformat(),
                       "more": interview.next_field(p, NO_DOCS) is not None}, ensure_ascii=False, default=str)
