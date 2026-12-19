"""MOCK government portal for testing. Local only. Login, OTP, captcha, application form, final submit, status.

It imitates the awkward parts of real portals so we can prove the agent hands them to a human.
Demo user: demo / demo123 (shown on the page). The OTP and captcha are displayed so a human tester can read them.
"""
import json
import os
import random
import sqlite3
import string
import sys
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, redirect, request, session

DB = Path(os.getenv("PORTAL_DB", Path(__file__).resolve().parent.parent / "data" / "portal.db"))
app = Flask(__name__)
app.secret_key = "mock-portal-not-a-secret"

STATUSES = ["submitted", "under_review", "query_raised", "approved", "rejected"]
REASONS = {
    "DOC_MISMATCH_NAME": "Name on the uploaded documents does not match the application.",
    "INCOME_CERT_EXPIRED": "Income certificate is older than the allowed period.",
    "BANK_NOT_SEEDED": "Bank account is not linked (seeded) with Aadhaar.",
    "LAND_RECORD_MISMATCH": "Land record details do not match the application.",
    "INCOMPLETE": "Application is incomplete.",
}
FIELDS = [("full_name", "Full name"), ("dob", "Date of birth"), ("gender", "Gender"), ("mobile", "Mobile number"),
          ("aadhaar_no", "Aadhaar number"), ("address", "Address"), ("village", "Village / locality"),
          ("district", "District"), ("state", "State"), ("pincode", "PIN code"), ("category", "Category"),
          ("annual_income", "Annual family income"), ("survey_no", "Land survey / gat no."), ("land_hectares", "Land area (ha)"),
          ("bank_account_no", "Bank account number"), ("ifsc", "IFSC"), ("disability_percent", "Disability %"),
          ("institution", "Institution"), ("course", "Course"), ("business_activity", "Business activity")]


def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute("create table if not exists apps(ref text primary key, scheme text, mobile text, data text, status text, reason text, updated text)")
    return c


CSS = """<style>body{font-family:system-ui;max-width:640px;margin:1rem auto;padding:0 1rem;color:#222}
input,select{width:100%;padding:.5rem;margin:.2rem 0 .8rem;box-sizing:border-box}button{padding:.6rem 1rem}
.box{border:1px solid #bbb;padding:.7rem;margin:.8rem 0;background:#fafafa}.cap{font:700 1.6rem monospace;letter-spacing:.3rem;
background:#eee;padding:.4rem;display:inline-block;text-decoration:line-through wavy #999}.mock{background:#fff3cd;padding:.4rem}</style>
<div class="mock">MOCK PORTAL for testing only. Not a government site.</div>"""


def page(body, title="Mock Portal"):
    return f"<!doctype html><title>{title}</title>{CSS}{body}"


@app.route("/")
def index():
    return redirect("/login")


@app.route("/login", methods=["GET", "POST"])
def login():
    err = ""
    if request.method == "POST":
        if request.form.get("userid") == "demo" and request.form.get("password") == "demo123" \
                and request.form.get("captcha", "").strip() == session.get("captcha"):
            session["otp"] = "".join(random.choices(string.digits, k=6))
            session["stage"] = "otp"
            return redirect("/otp")
        err = "Wrong user id, password or captcha."
    if request.args.get("scheme"):
        session["scheme"] = request.args["scheme"]
    session["captcha"] = "".join(random.choices("ABCDEFGHJKMNPQRSTUVWXYZ23456789", k=5))
    return page(f"""<h2>Citizen login</h2><p>Demo user: <b>demo</b> / <b>demo123</b></p><p style="color:#b00">{err}</p>
    <form method="post"><label>User ID</label><input name="userid" autocomplete="off">
    <label>Password</label><input name="password" type="password" autocomplete="off">
    <label>Captcha: <span class="cap" id="captcha-text">{session['captcha']}</span></label><input name="captcha" autocomplete="off">
    <button type="submit" id="login-btn">Login</button></form>""", "Login")


@app.route("/otp", methods=["GET", "POST"])
def otp():
    if session.get("stage") != "otp":
        return redirect("/login")
    err = ""
    if request.method == "POST":
        if request.form.get("otp", "").strip() == session.get("otp"):
            session["stage"] = "in"
            return redirect("/dashboard")
        err = "Wrong OTP."
    return page(f"""<h2>Enter OTP</h2><p style="color:#b00">{err}</p>
    <div class="box" id="sms">SMS inbox (mock): your OTP is <b id="otp-text">{session['otp']}</b></div>
    <form method="post"><input name="otp" autocomplete="off" placeholder="6-digit OTP"><button type="submit">Verify</button></form>""", "OTP")


@app.route("/dashboard")
def dashboard():
    if session.get("stage") != "in":
        return redirect("/login")
    sch = session.get("scheme", "pm-kisan")
    return page(f"""<h2>Dashboard</h2><p>Welcome, demo user.</p>
    <p><a data-start-application href="/apply/{sch}" id="start-link">Start a new application: {sch}</a></p>
    <p><a href="/status">Check application status</a></p>""")


@app.route("/start/<scheme>")
def start(scheme):
    return redirect(f"/apply/{scheme}")


@app.route("/apply/<scheme>")
def apply_form(scheme):
    if session.get("stage") != "in":
        return redirect("/login")
    rows = "".join(f'<label>{lab}</label><input name="{k}" autocomplete="off">' for k, lab in FIELDS)
    return page(f"""<h2>Application: {scheme}</h2><form id="application" method="post" action="/submit">
    <input type="hidden" name="scheme" value="{scheme}">{rows}
    <div class="box"><label><input type="checkbox" name="declaration" style="width:auto"> I declare the information is true.</label></div>
    <button type="submit" id="final-submit" data-final-submit>Final Submit</button></form>""", "Application")


@app.route("/submit", methods=["POST"])
def submit():
    if session.get("stage") != "in":
        return redirect("/login")
    if not request.form.get("declaration"):
        return page("<h3>Please tick the declaration.</h3><a href='javascript:history.back()'>Back</a>")
    c = db()
    n = c.execute("select count(*) from apps").fetchone()[0] + 1
    ref = f"MOCK-{datetime.now():%Y}-{n:06d}"
    data = {k: v for k, v in request.form.items() if k not in ("declaration", "scheme")}
    c.execute("insert into apps values(?,?,?,?,?,?,?)", (ref, request.form["scheme"], data.get("mobile", ""), json.dumps(data), "submitted", "", datetime.now().isoformat()))
    c.commit()
    return redirect(f"/confirmation?ref={ref}")


@app.route("/confirmation")
def confirmation():
    return page(f"""<h2>Application received</h2><p>Your reference number:</p>
    <p class="box"><b id="reference-number">{request.args.get('ref','')}</b></p><p>Keep it safe. Use it on the status page.</p>""", "Done")


@app.route("/status", methods=["GET", "POST"])
def status_page():
    out = ""
    if request.method == "POST":
        r = db().execute("select * from apps where ref=?", (request.form.get("ref", ""),)).fetchone()
        out = f"<div class='box' id='status-result'>Status: <b>{r['status']}</b> {REASONS.get(r['reason'], '')}</div>" if r else "<p>Not found.</p>"
    return page(f"""<h2>Application status</h2><form method="post"><input name="ref" placeholder="Reference number"><button>Check</button></form>{out}""", "Status")


@app.route("/api/status")
def api_status():
    r = db().execute("select * from apps where ref=?", (request.args.get("ref", ""),)).fetchone()
    if not r:
        return jsonify({"found": False}), 404
    return jsonify({"found": True, "ref": r["ref"], "status": r["status"], "reason_code": r["reason"],
                    "reason": REASONS.get(r["reason"], ""), "updated": r["updated"]})


@app.route("/officer", methods=["GET", "POST"])
def officer():
    """Mock officer desk: lets a tester move an application along or reject it."""
    c = db()
    if request.method == "POST":
        c.execute("update apps set status=?, reason=?, updated=? where ref=?",
                  (request.form["status"], request.form.get("reason", ""), datetime.now().isoformat(), request.form["ref"]))
        c.commit()
    rows = c.execute("select ref,scheme,status,reason from apps order by rowid desc").fetchall()
    opts = "".join(f"<option>{s}</option>" for s in STATUSES)
    rs = "<option value=''>-</option>" + "".join(f"<option>{k}</option>" for k in REASONS)
    items = "".join(f"<li>{r['ref']} ({r['scheme']}): {r['status']} {r['reason']}</li>" for r in rows)
    return page(f"""<h2>Officer desk (mock)</h2><ul id="apps">{items}</ul><form method="post"><input name="ref" placeholder="Reference">
    <select name="status">{opts}</select><select name="reason">{rs}</select><button>Update</button></form>""", "Officer")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5055
    app.run(host="127.0.0.1", port=port, debug=False)
