"""Match every active scheme against a profile, rank, and flag schemes that cannot be combined."""
from . import rules, schemes
from .documents import missing_docs_for

STATUS_ORDER = {"eligible": 0, "need_more_info": 1, "unverified": 2, "not_eligible": 3}


def effort(scheme: dict, user_docs: set[str]) -> int:
    """1 (easy) .. 5 (hard): offline visit, plus one point per missing document."""
    e = 1 + (1 if scheme["apply"]["mode"] == "offline" else 0) + len(missing_docs_for(scheme, user_docs))
    return min(e, 5)


def deadline_days(scheme: dict, today):
    from datetime import date
    d = scheme.get("deadline", {}).get("date")
    return (date.fromisoformat(d) - today).days if d else None


def match_all(profile: dict, user_docs: set[str] | None = None, today=None) -> list[dict]:
    from . import config
    today = today or config.today()
    user_docs = user_docs or set()
    out = []
    for s in schemes.all_active():
        r = rules.evaluate_scheme(s, profile, today)
        r.update(group=s["group"], level=s["level"], benefit=s["benefit"], summary=s["summary"],
                 effort=effort(s, user_docs), deadline=s.get("deadline"), deadline_days=deadline_days(s, today),
                 apply=s["apply"], docs_required=s["docs_required"], verification_note=s.get("verification_note", ""),
                 combines_with=s.get("combines_with", []))
        out.append(r)
    # rank: status, then bigger benefit, then easier, then sooner deadline
    out.sort(key=lambda r: (STATUS_ORDER[r["status"]], -r["benefit"]["tier"], r["effort"],
                            r["deadline_days"] if r["deadline_days"] is not None else 10**6, r["name"]))
    for i, r in enumerate([x for x in out if x["status"] == "eligible"], 1):
        r["rank"] = i
    return out


def find_conflicts(results: list[dict]) -> list[dict]:
    """Conflicts between schemes the user is (or may be) eligible for."""
    live = {r["scheme_id"] for r in results if r["status"] in ("eligible", "need_more_info", "unverified")}
    seen, out = set(), []
    for s in schemes.all_active():
        if s["id"] not in live:
            continue
        for c in s.get("conflicts", []):
            key = tuple(sorted((s["id"], c["with"])))
            if c["with"] in live and key not in seen:
                seen.add(key)
                out.append({"a": s["id"], "b": c["with"], "reason": c["reason"], "verified": c.get("verified", False)})
    return out
