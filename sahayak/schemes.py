"""Scheme store: versioned rules in SQLite, seeded from schemes_seed.py. Edits create a new version, old ones stay."""
import json
import re
from datetime import date

import copy
import os

from . import config
from .schemes_seed import SCHEMES


class _LazyDb:
    def __getattr__(self, name):
        from . import db as real
        return getattr(real, name)


db = _LazyDb()
STATIC = os.environ.get("SAHAYAK_STATIC") == "1"   # the in-browser demo: no database, the built-in schemes are used as they are

REQUIRED_KEYS = {"id", "name", "rules", "source_url", "verified", "level", "group"}
OPS = {"eq", "ne", "in", "not_in", "gte", "lte", "gt", "lt", "between"}


def _check_cond(c):
    if "all_of" in c or "any_of" in c:
        for s in c.get("all_of", c.get("any_of", [])):
            _check_cond(s)
        return
    if c.get("op") not in OPS or "field" not in c or "value" not in c:
        raise ValueError(f"bad condition: {c}")


def validate(s: dict) -> dict:
    """Raise ValueError if a scheme document is malformed. A scheme can only be verified with a source and a date."""
    missing = REQUIRED_KEYS - set(s)
    if missing:
        raise ValueError(f"missing keys: {sorted(missing)}")
    if not s["rules"]:
        raise ValueError("a scheme needs at least one rule")
    ids = [r["id"] for r in s["rules"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate rule ids")
    for r in s["rules"]:
        _check_cond(r["cond"])
    urls = [("source_url", s.get("source_url")), ("apply.url", (s.get("apply") or {}).get("url")),
            ("grievance.url", (s.get("grievance") or {}).get("url"))] + [("extra_sources", u) for u in s.get("extra_sources") or []]
    for name, u in urls:   # a "javascript:" link would run in the visitor's browser
        if u and not (isinstance(u, str) and re.match(r"https?://[^\s<>\"']+$", u)):
            raise ValueError(f"{name} must be a web address starting with http:// or https://")
    if not re.match(r"https?://", (s.get("apply") or {}).get("url") or ""):
        raise ValueError("apply.url must be a web address starting with http:// or https://")
    if s["verified"]:
        if not s.get("source_url", "").startswith("http"):
            raise ValueError("verified scheme needs a source_url")
        try:
            date.fromisoformat(s.get("last_verified") or "")
        except ValueError:
            raise ValueError("verified scheme needs last_verified as YYYY-MM-DD")
    return s


def seed(force=False):
    db.init()
    active = {r["id"]: json.loads(r["data"]) for r in db.q("select id,data from schemes where active=1")}
    for s in SCHEMES:
        cur = active.get(s["id"])
        if force or cur is None:
            save(s, new_version=False)
        elif _from_seed(cur) and _strip(cur) != _strip(s):
            save(s)  # the release changed a scheme nobody edited by hand: new version; admin edits are never overwritten


def _from_seed(cur: dict) -> bool:
    if "_source" in cur:
        return cur["_source"] == "seed"
    # rows saved before the tag existed: seed-made unless the audit log shows an admin save for this scheme
    return not db.q("select 1 from audit where actor='admin' and event='scheme_saved' and detail like ?", (f'%"id": "{cur["id"]}"%',))


def _strip(s: dict) -> dict:
    return {k: v for k, v in s.items() if k not in ("rules_version", "_source")}


def save(s: dict, new_version=True, user="system") -> int:
    validate(s)
    s = dict(s, _source="seed" if user == "system" else "admin")
    cur = db.q("select max(version) v from schemes where id=?", (s["id"],))[0]["v"]
    v = (cur + 1) if (cur and new_version) else (cur or 1)
    if cur and new_version:
        db.x("update schemes set active=0 where id=?", (s["id"],))
    s = dict(s, rules_version=v)
    db.x("insert or replace into schemes(id,version,data,active) values(?,?,?,1)",
         (s["id"], v, json.dumps(s, ensure_ascii=False)))
    db.audit(0, user, "scheme_saved", {"id": s["id"], "version": v, "verified": s["verified"]})
    return v


def all_active() -> list[dict]:
    if STATIC:
        return sorted((copy.deepcopy(s) for s in SCHEMES), key=lambda s: s["id"])
    return [json.loads(r["data"]) for r in db.q("select data from schemes where active=1 order by id")]


def get(scheme_id: str) -> dict | None:
    if STATIC:
        return next((copy.deepcopy(s) for s in SCHEMES if s["id"] == scheme_id), None)
    r = db.q("select data from schemes where id=? and active=1", (scheme_id,))
    return json.loads(r[0]["data"]) if r else None


def history(scheme_id: str) -> list[dict]:
    return [{"version": r["version"], "updated_at": r["updated_at"], "active": r["active"]}
            for r in db.q("select version,updated_at,active from schemes where id=? order by version", (scheme_id,))]


def mark_verified(scheme_id: str, source_url: str, user="admin") -> int:
    s = get(scheme_id)
    s.update(verified=True, source_url=source_url, last_verified=config.today().isoformat())
    return save(s, user=user)
