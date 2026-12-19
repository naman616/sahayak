"""Application tracking: status, follow-ups, plain-language rejection help, grievance drafts."""
from datetime import date, timedelta

import requests

from . import config, db, schemes
from .security import mask_pii

STUCK_AFTER_DAYS = 30
FOLLOWUP_PLAN = [(7, "Check the status on the portal with your reference number."),
                 (21, "If nothing changed, call or visit the scheme helpdesk / office and ask what is pending."),
                 (45, "Still no answer? File a grievance (we will draft it).")]  # cadence is an assumption
NEXT_ACTION = {
    "draft": "Review every pre-filled field.", "ready": "Start the browser and finish login, OTP, captcha and submit yourself.",
    "filling": "Finish login in the browser window and press Submit yourself.",
    "submitted": "Wait. Check the status in about a week.", "under_review": "Wait. Keep your phone on for calls or SMS.",
    "query_raised": "The office asked you for something. Read the query and reply with the papers.",
    "approved": "Check that the money / benefit reached you. Keep the approval letter.",
    "rejected": "Read why it was rejected, fix the cause and re-apply or appeal.",
}
REJECTION_HELP = {
    "DOC_MISMATCH_NAME": ("The spelling of your name differs between documents.", [
        "Compare the name on Aadhaar, bank passbook and land/income records.",
        "Ask the office that issued the wrong one to correct it (or ask the scheme office what proof they accept).",
        "Re-apply or appeal with matching documents."]),
    "INCOME_CERT_EXPIRED": ("Your income certificate is too old.", [
        "Apply for a fresh income certificate (Aaple Sarkar / Setu centre in Maharashtra).",
        "Upload the new certificate and appeal or re-apply."]),
    "BANK_NOT_SEEDED": ("Your bank account is not linked to Aadhaar, so the payment cannot be made.", [
        "Ask your bank to link (seed) the account with Aadhaar and enable DBT.",
        "Ask the scheme office to re-process after the bank confirms."]),
    "LAND_RECORD_MISMATCH": ("Land details on the application do not match the land record.", [
        "Download a fresh 7/12 and 8A extract and compare survey number, area and owner name.",
        "Correct the application or ask the Talathi to fix the record."]),
    "INCOMPLETE": ("The application was missing information or papers.", [
        "Open the application, check every field and attach every document, then re-submit."]),
}


def _event(app_id, user_id, status, note=""):
    db.x("insert into status_events(application_id,user_id,status,note) values(?,?,?,?)", (app_id, user_id, status, note))


def schedule_followup(user_id: int, app_id: int, days: int, note: str) -> int:
    due = (config.today() + timedelta(days=int(days))).isoformat()
    fid = db.x("insert into followups(application_id,user_id,due_date,note) values(?,?,?,?)", (app_id, user_id, due, note))
    db.audit(user_id, "tool", "schedule_followup", {"app_id": app_id, "due": due})
    return fid


def mark_submitted(app_id: int, ref: str) -> None:
    app = db.q("select * from applications where id=?", (app_id,))[0]
    db.x("update applications set status='submitted', reference_no=?, next_action=?, updated_at=datetime('now') where id=?",
         (ref, NEXT_ACTION["submitted"], app_id))
    _event(app_id, app["user_id"], "submitted", f"Submitted by the user on the portal. Reference {ref}")
    for days, note in FOLLOWUP_PLAN:
        schedule_followup(app["user_id"], app_id, days, note)
    db.audit(app["user_id"], "user", "submitted_on_portal", {"app_id": app_id, "reference": ref})


def set_status(user_id: int, app_id: int, status: str, note: str = "", reason_code: str = "") -> None:
    db.x("update applications set status=?, next_action=?, updated_at=datetime('now') where id=?",
         (status, NEXT_ACTION.get(status, ""), app_id))
    _event(app_id, user_id, status, (f"[{reason_code}] " if reason_code else "") + note)


def check_status(user_id: int, app_id: int) -> dict:
    """Ask the portal for the status. Only our local mock portal can be queried automatically."""
    app = db.q("select * from applications where id=? and user_id=?", (app_id, user_id))[0]
    s = schemes.get(app["scheme_id"])
    if not app["reference_no"]:
        return {"ok": False, "message": "No reference number yet. Submit the form on the portal first.", "status": app["status"]}
    if not (app["portal_base"] or "").startswith(("http://127.0.0.1", "http://localhost")):
        return {"ok": True, "manual": True, "status": app["status"], "message": "Check this on the official portal.", "url": s["apply"]["url"]}
    try:
        r = requests.get(app["portal_base"].rstrip("/") + "/api/status", params={"ref": app["reference_no"]}, timeout=5)
        d = r.json()
    except Exception as e:
        return {"ok": False, "message": f"Portal not reachable ({type(e).__name__}).", "status": app["status"]}
    if d.get("found") and d["status"] != app["status"]:
        set_status(user_id, app_id, d["status"], d.get("reason", ""), d.get("reason_code", ""))
    db.audit(user_id, "tool", "check_status", {"app_id": app_id, "status": d.get("status")})
    return {"ok": True, "status": d.get("status", app["status"]), "reason_code": d.get("reason_code", ""), "reason": d.get("reason", "")}


def is_stuck(app: dict, today: date | None = None) -> bool:
    today = today or config.today()
    if app["status"] not in ("submitted", "under_review", "query_raised"):
        return False
    last = db.q("select max(ts) t from status_events where application_id=?", (app["id"],))[0]["t"]
    return bool(last) and (today - date.fromisoformat(last[:10])).days >= STUCK_AFTER_DAYS


def due_followups(user_id: int, today: date | None = None) -> list[dict]:
    today = (today or config.today()).isoformat()
    return db.q("select * from followups where user_id=? and done=0 and due_date<=? order by due_date", (user_id, today))


def explain(user_id: int, app_id: int) -> dict:
    app = db.q("select * from applications where id=? and user_id=?", (app_id, user_id))[0]
    ev = db.q("select * from status_events where application_id=? order by id desc", (app_id,))
    note = next((e["note"] for e in ev if e["status"] == "rejected"), "")
    code = note[1:note.index("]")] if note.startswith("[") and "]" in note else ""
    if app["status"] == "rejected":
        why, steps = REJECTION_HELP.get(code, ("The portal gave this reason: " + (note or "none given") + ". We cannot know more than the office wrote.",
                                               ["Ask the office for the exact reason in writing.", "Fix the cause and appeal or re-apply."]))
        return {"state": "rejected", "why": why, "steps": steps + ["If the office does not respond, we can draft a grievance."], "code": code}
    if is_stuck(app):
        return {"state": "stuck", "why": f"No change for {STUCK_AFTER_DAYS}+ days.",
                "steps": ["Contact the scheme office with your reference number.", "If still no answer, file a grievance (draft available)."], "code": ""}
    return {"state": app["status"], "why": NEXT_ACTION.get(app["status"], ""), "steps": [], "code": ""}


def draft_grievance(user_id: int, app_id: int) -> dict:
    """Plain, polite, factual draft. No full ID numbers, no promises, no fee. The user reviews and files it themselves."""
    app = db.q("select * from applications where id=? and user_id=?", (app_id, user_id))[0]
    s = schemes.get(app["scheme_id"])
    info = explain(user_id, app_id)
    import json
    f = json.loads(app["fields"])
    name = (f.get("full_name", {}).get("value") or "Applicant")
    channel = s.get("grievance", {"channel": "CPGRAMS", "url": "https://pgportal.gov.in/"})
    ev = db.q("select ts,status,note from status_events where application_id=? order by id", (app_id,))
    history = "\n".join(f"- {e['ts'][:10]}: {e['status']}" + (f" ({e['note']})" if e["note"] else "") for e in ev)
    issue = {"rejected": "my application was rejected and I would like the decision reviewed.",
             "stuck": "my application has had no update for more than 30 days."}.get(info["state"], "I would like an update on my application.")
    body = f"""To: The Grievance Officer / Nodal Officer, {s['ministry']}
Subject: Request to review application {app['reference_no'] or '(reference pending)'} under {s['name']}

Respected Sir/Madam,

I, {name}, applied under {s['name']} (reference no. {app['reference_no'] or 'not available'}). I am writing because {issue}

What happened so far:
{history}

Reason shown on the portal: {info['why']}

I request you to: (1) tell me the exact reason for the present status, (2) tell me which document or correction is needed, and (3) review my application on its merits.

I am ready to provide any document the office asks for. I have not paid and will not pay any fee or agent for this application.

Thank you.
{name}
Contact: (add your phone number here)
Documents available on request: Aadhaar (masked copy), bank passbook, land/income certificate as applicable."""
    body = mask_pii(body)
    db.audit(user_id, "tool", "draft_grievance", {"app_id": app_id, "channel": channel["channel"]})
    return {"channel": channel["channel"], "url": channel["url"], "text": body,
            "how": ("First write to the scheme's own office / helpdesk and keep the receipt. If there is no reply, file this on " +
                    channel["channel"] + f" ({channel['url']}). CPGRAMS is the central government's public grievance portal. Filing is free.")}
