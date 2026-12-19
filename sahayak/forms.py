"""Pre-fill an application from the profile and the user's documents, keep every field reviewable and editable.

Sensitive numbers (Aadhaar, account) are never stored in the application row or shown: only masked text is.
The real value is read from the encrypted vault at the moment the browser is filled.
"""
import json
import os
import re
import subprocess
import sys
import uuid

from . import config, db, documents, schemes, security

MASKED_KEYS = {"aadhaar_no", "bank_account_no"}
# key, label, tag ("core" = always shown), required
FIELD_DEFS = [
    ("full_name", "Full name (as on Aadhaar)", "core", True), ("dob", "Date of birth", "core", True),
    ("gender", "Gender", "core", True), ("mobile", "Mobile number (linked to Aadhaar)", "core", True),
    ("aadhaar_no", "Aadhaar number", "core", True), ("address", "Address", "core", True),
    ("village", "Village / locality", "core", True), ("district", "District", "core", True),
    ("state", "State", "core", True), ("pincode", "PIN code", "core", True),
    ("category", "Category (caste)", "caste", True), ("annual_income", "Annual family income (Rs)", "income", True),
    ("survey_no", "Land survey / gat number", "land", True), ("land_hectares", "Land area (hectares)", "land", True),
    ("bank_account_no", "Bank account number", "bank", True), ("ifsc", "Bank IFSC code", "bank", True),
    ("disability_percent", "Disability percentage", "disability", True),
    ("institution", "College / institution name", "student", True), ("course", "Course", "student", True),
    ("business_activity", "Business activity you plan or run", "business", True),
]
SRC_DOC, SRC_ANS, SRC_NONE, SRC_USER = "Your document", "Your interview answers", "Not found: please enter", "You typed this"


def _private_doc_fields(user_id: int) -> dict:
    """Latest uploaded document per type -> full (unmasked) fields. Only used in memory."""
    out = {}
    for d in db.q("select id,doc_type,filename,vault_path from documents where user_id=? order by id", (user_id,)):
        try:
            r = documents.read_document(d["filename"], security.vault_get(d["vault_path"]), d["doc_type"], private=True)
        except Exception:
            continue
        if r.get("ok"):
            out[d["doc_type"]] = r["fields"]
    return out


def _candidates(profile: dict, docs: dict) -> dict:
    """key -> (value, source). Documents win over answers for identity fields."""
    c = {}

    def put(k, v, s):
        if v not in (None, "") and k not in c:
            c[k] = (v, s)
    aad = docs.get("aadhaar", {})
    put("full_name", aad.get("name"), SRC_DOC)
    put("dob", aad.get("dob"), SRC_DOC)
    put("aadhaar_no", re.sub(r"\D", "", aad.get("aadhaar_no", "")) or None, SRC_DOC)
    addr = aad.get("address") or next((d.get("address") for d in docs.values() if d.get("address")), None)
    put("address", addr, SRC_DOC)
    if addr:
        m = re.search(r"\b\d{6}\b", addr)
        put("pincode", m.group(0) if m else None, SRC_DOC)
    put("full_name", profile.get("full_name") or next((d.get("name") for d in docs.values() if d.get("name")), None), SRC_DOC)
    put("dob", profile.get("dob"), SRC_ANS)
    put("gender", profile.get("gender"), SRC_ANS)
    put("state", profile.get("state"), SRC_ANS)
    put("district", profile.get("district"), SRC_ANS)
    put("category", profile.get("category"), SRC_ANS)
    inc = docs.get("income_certificate", {}).get("annual_income")
    put("annual_income", (re.sub(r"\D", "", inc) if inc else None) or profile.get("annual_family_income"),
        SRC_DOC if inc else SRC_ANS)
    land = docs.get("land_record", {})
    put("survey_no", land.get("survey_no"), SRC_DOC)
    put("land_hectares", land.get("land_hectares") or profile.get("land_hectares"), SRC_DOC if land.get("land_hectares") else SRC_ANS)
    bank = docs.get("bank_passbook", {})
    put("bank_account_no", bank.get("account_no"), SRC_DOC)
    put("ifsc", bank.get("ifsc"), SRC_DOC)
    put("disability_percent", docs.get("disability_certificate", {}).get("disability_percent") or profile.get("disability_percent"), SRC_ANS)
    put("mobile", profile.get("mobile"), SRC_ANS)
    put("village", profile.get("village"), SRC_ANS)
    return c


def _display(key: str, value) -> str:
    return security.mask_obj({key: str(value)})[key] if key in MASKED_KEYS else str(value)


def prefill(user_id: int, scheme_id: str) -> int:
    """Create or refresh the draft application. User edits made earlier are kept."""
    s = schemes.get(scheme_id)
    profile = db.get_profile(user_id)
    cand = _candidates(profile, _private_doc_fields(user_id))
    tags = {"core"} | set(s.get("form_tags", []))
    existing = db.q("select id,fields from applications where user_id=? and scheme_id=? and status in ('draft','ready')", (user_id, scheme_id))
    old = json.loads(existing[0]["fields"]) if existing else {}
    fields = {}
    for key, lab, tag, req in FIELD_DEFS:
        if tag not in tags:
            continue
        if old.get(key, {}).get("source") == SRC_USER:
            fields[key] = old[key]
            continue
        if key in cand:
            v, src = cand[key]
            fields[key] = {"label": lab, "value": None if key in MASKED_KEYS else str(v), "display": _display(key, v),
                           "source": src, "required": req, "locked": key in MASKED_KEYS}
        else:
            fields[key] = {"label": lab, "value": "", "display": "", "source": SRC_NONE, "required": req, "locked": False}
    next_action = "Review every field, fix anything wrong, then approve for filling." if fields else "Nothing to fill."
    if existing:
        app_id = existing[0]["id"]
        db.x("update applications set fields=?, next_action=?, updated_at=datetime('now') where id=?",
             (json.dumps(fields, ensure_ascii=False), next_action, app_id))
    else:
        app_id = db.x("insert into applications(user_id,scheme_id,status,fields,next_action,portal_base) values(?,?,?,?,?,?)",
                      (user_id, scheme_id, "draft", json.dumps(fields, ensure_ascii=False), next_action, config.PORTAL_URL))
        db.x("insert into status_events(application_id,user_id,status,note) values(?,?,?,?)", (app_id, user_id, "draft", "Prefilled for review"))
    db.audit(user_id, "tool", "prefill_form", {"scheme": scheme_id, "app_id": app_id,
                                                "missing": [k for k, f in fields.items() if f["source"] == SRC_NONE]})
    return app_id


def get_application(app_id: int) -> dict:
    r = db.q("select * from applications where id=?", (app_id,))[0]
    r["fields"] = json.loads(r["fields"])
    return r


def update_field(user_id: int, app_id: int, key: str, value: str) -> None:
    app = get_application(app_id)
    if app["user_id"] != user_id or key not in app["fields"]:
        raise KeyError(key)
    if app["status"] not in ("draft", "ready"):
        raise PermissionError("This application was already sent. It can no longer be edited.")
    f = app["fields"][key]
    if f.get("locked"):
        raise PermissionError("This field comes from a document and is shown masked. Upload a corrected document to change it.")
    if re.search(r"password|otp|captcha", key, re.I):
        raise PermissionError("Not allowed.")
    value = security.mask_pii(value) if security.AADHAAR.search(value) else value  # never keep a typed Aadhaar in a plain field
    f.update(value=value, display=value, source=SRC_USER if value else SRC_NONE)
    db.x("update applications set fields=?, updated_at=datetime('now') where id=?", (json.dumps(app["fields"], ensure_ascii=False), app_id))
    db.audit(user_id, "user", "edit_field", {"app_id": app_id, "field": key})


def missing_required(app: dict) -> list[str]:
    return [k for k, f in app["fields"].items() if f["required"] and not (f["value"] or f.get("locked") and f["source"] != SRC_NONE)]


def approve_for_filling(user_id: int, app_id: int) -> None:
    app = get_application(app_id)
    if app["user_id"] != user_id:
        raise PermissionError("Not your application.")
    if app["status"] != "draft":   # a submitted application must never go back to "ready" and be filled a second time
        raise ValueError("This application is already " + app["status"].replace("_", " ") + ".")
    m = missing_required(app)
    if m:
        raise ValueError("Still missing: " + ", ".join(app["fields"][k]["label"] for k in m))
    db.x("update applications set status='ready', next_action='Start the browser. You will log in, enter OTP and captcha yourself.' where id=?", (app_id,))
    db.audit(user_id, "user", "approve_for_filling", {"app_id": app_id})


def fill_values(app_id: int) -> dict:
    """Actual values for the browser, resolved from the vault. Never logged, never returned to the LLM."""
    app = get_application(app_id)
    docs = _private_doc_fields(app["user_id"])
    cand = _candidates(db.get_profile(app["user_id"]), docs)
    out = {}
    for k, f in app["fields"].items():
        if k in MASKED_KEYS:
            if k in cand:
                out[k] = str(cand[k][0])
        elif f["value"]:
            out[k] = f["value"]
    return out


# ------------------------------------------------------------------ browser job
def start_fill(user_id: int, app_id: int) -> str:
    """Launch the Playwright runner in its own process. It fills the form, then waits for the human to submit."""
    app = get_application(app_id)
    if app["status"] != "ready":
        raise ValueError("Approve the reviewed fields first.")
    job = uuid.uuid4().hex[:10]
    (config.DATA_DIR / "jobs").mkdir(exist_ok=True)
    payload = {"job": job, "app_id": app_id, "scheme_id": app["scheme_id"], "portal_url": app["portal_base"],
               "values": fill_values(app_id), "headed": config.HEADED, "cdp_port": int(os.getenv("RUNNER_CDP_PORT", "0")) or None, "status_file": str(config.DATA_DIR / "jobs" / f"{job}.json")}
    (config.DATA_DIR / "jobs" / f"{job}.json").write_text(json.dumps({"state": "starting"}), encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-m", "sahayak.form_runner"], stdin=subprocess.PIPE, cwd=str(config.ROOT),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _PROCS[job] = p
    p.stdin.write(json.dumps(payload).encode("utf-8"))
    p.stdin.close()
    db.x("update applications set status='filling', next_action='A browser window opened. Log in, enter the OTP and captcha yourself.' where id=?", (app_id,))
    db.audit(user_id, "tool", "start_fill", {"app_id": app_id, "job": job, "fields": sorted(payload["values"])})
    return job


_PROCS: dict = {}


def stop_job(job: str) -> None:
    """Close the browser helper (used by tests and when the user cancels)."""
    p = _PROCS.pop(job, None)
    if p and p.poll() is None:
        p.terminate()


def job_status(job: str) -> dict:
    p = config.DATA_DIR / "jobs" / f"{job}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"state": "unknown"}
