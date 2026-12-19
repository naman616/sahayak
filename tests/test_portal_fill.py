"""End to end against the LOCAL mock portal only. A test thread plays the human (login, OTP, captcha, final submit)
through the browser's debug port; the agent code never does those steps, and the guards prove it cannot."""
import json
import time
from pathlib import Path

import pytest
import requests
from playwright.sync_api import sync_playwright

from sahayak import db, form_runner, forms, schemes, tools, tracker

ROOT = Path(__file__).resolve().parent.parent
CDP = 9341


def wait_for(fn, timeout=60, step=0.3):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    raise TimeoutError


def test_guards_refuse_sensitive_inputs_and_clicks(portal):
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        page.goto(portal + "/login")
        for key in ("password", "captcha"):
            with pytest.raises(form_runner.GuardError):
                form_runner.safe_fill(page, key, "x")
        assert page.input_value('[name="password"]') == "" and page.input_value('[name="captcha"]') == ""
        b.close()
    with pytest.raises(form_runner.GuardError):
        form_runner.check_fill_allowed({"type": "text", "name": "otp"})
    with pytest.raises(form_runner.GuardError):
        form_runner.check_fill_allowed({"type": "text", "name": "x", "placeholder": "Enter captcha"})
    with pytest.raises(form_runner.GuardError):
        form_runner.check_click_allowed({"type": "submit", "id": "final-submit", "data-final-submit": ""})
    with pytest.raises(form_runner.GuardError):
        form_runner.check_click_allowed({"id": "login-btn", "type": "submit"})
    form_runner.check_click_allowed({"data-start-application": "", "id": "start-link", "text": "Start a new application: pm-kisan"})


def test_runner_source_has_exactly_one_click_and_no_submit():
    src = (ROOT / "sahayak" / "form_runner.py").read_text(encoding="utf-8")
    assert src.count(".click(") == 1 and ".press(" not in src and "requests.post" not in src and "dispatch_event" not in src


def test_full_flow_farmer_fills_form_and_human_submits(uid, portal, monkeypatch, request):
    monkeypatch.setenv("RUNNER_CDP_PORT", str(CDP))
    profile = {"state": "Maharashtra", "district": "Pune", "dob": "1990-06-12", "gender": "male", "occupation": "farmer",
               "residence": "rural", "owns_agri_land": True, "land_hectares": 1.2, "annual_family_income": 90000, "category": "general"}
    db.set_profile(uid, profile)
    for f in sorted((ROOT / "sample_docs" / "pune_farmer").glob("*.txt")):
        tools.ingest_document(uid, f.name, f.read_bytes())
    app_id = forms.prefill(uid, "pm-kisan")
    app = forms.get_application(app_id)
    F = app["fields"]
    assert F["full_name"]["value"] == "Ramesh Shankar Patil" and F["full_name"]["source"] == forms.SRC_DOC
    assert F["aadhaar_no"]["display"].endswith("5678") and "4999" not in F["aadhaar_no"]["display"] and F["aadhaar_no"]["value"] is None and F["aadhaar_no"]["locked"]
    assert F["bank_account_no"]["display"].endswith("8901") and "9123" not in F["bank_account_no"]["display"]
    assert F["survey_no"]["value"] == "112/2" and F["pincode"]["value"] == "412201" and F["district"]["value"] == "Pune"
    assert "499912345678" not in json.dumps(app["fields"])               # full numbers are not stored in the application
    assert set(forms.missing_required(app)) == {"mobile", "village"}      # honest about what it could not find
    with pytest.raises(ValueError):
        forms.approve_for_filling(uid, app_id)
    with pytest.raises(PermissionError):
        forms.update_field(uid, app_id, "aadhaar_no", "1")
    forms.update_field(uid, app_id, "mobile", "9876501234")
    forms.update_field(uid, app_id, "village", "Loni Kalbhor")
    forms.approve_for_filling(uid, app_id)
    assert forms.get_application(app_id)["status"] == "ready"

    job = forms.start_fill(uid, app_id)
    request.addfinalizer(lambda: forms.stop_job(job))
    with sync_playwright() as p:
        browser = wait_for(lambda: _connect(p), 60)
        page = wait_for(lambda: _portal_page(browser), 30)
        # ---- the human: login, captcha, OTP
        page.wait_for_selector("#captcha-text")
        assert forms.job_status(job)["state"] == "waiting_for_login"
        assert requests.get(portal + "/officer").text.count("MOCK-") == 0
        cap = page.inner_text("#captcha-text")
        page.fill('[name="userid"]', "demo")
        page.fill('[name="password"]', "demo123")
        page.fill('[name="captcha"]', cap)
        page.click("#login-btn")
        page.wait_for_selector("#otp-text")
        page.fill('[name="otp"]', page.inner_text("#otp-text"))
        page.click("text=Verify")
        # ---- the agent clicks the start link by itself and fills the form
        wait_for(lambda: forms.job_status(job)["state"] == "awaiting_review_and_submit", 60)
        st = forms.job_status(job)
        assert st["refused"] == [] and {"full_name", "aadhaar_no", "bank_account_no", "survey_no", "mobile"} <= set(st["filled"])
        assert page.evaluate("location.pathname") == "/apply/pm-kisan"
        assert page.input_value('[name="full_name"]') == "Ramesh Shankar Patil"
        assert page.input_value('[name="aadhaar_no"]') == "499912345678"   # real value goes only into the browser the user watches
        assert page.input_value('[name="ifsc"]') == "SBIN0001234" and page.input_value('[name="mobile"]') == "9876501234"
        assert not page.is_checked('[name="declaration"]')                 # the declaration is the user's to tick
        # ---- nothing was submitted by the agent
        assert tracker  # noqa
        assert requests.get(portal + "/officer").text.count("MOCK-") == 0
        assert db.q("select status from applications where id=?", (app_id,))[0]["status"] == "filling"
        # ---- the human submits
        page.check('[name="declaration"]')
        page.click("#final-submit")
        wait_for(lambda: forms.job_status(job)["state"] == "submitted", 30)
        browser.close()
    ref = forms.job_status(job)["reference"]
    a = db.q("select * from applications where id=?", (app_id,))[0]
    assert a["status"] == "submitted" and a["reference_no"] == ref and ref.startswith("MOCK-")
    assert len(db.q("select * from followups where application_id=?", (app_id,))) == 3
    assert tracker.check_status(uid, app_id)["status"] == "submitted"
    # ---- officer rejects: tracker explains and drafts a grievance
    requests.post(portal + "/officer", data={"ref": ref, "status": "rejected", "reason": "BANK_NOT_SEEDED"})
    assert tracker.check_status(uid, app_id)["status"] == "rejected"
    info = tracker.explain(uid, app_id)
    assert info["state"] == "rejected" and "linked to Aadhaar" in info["why"]
    g = tracker.draft_grievance(uid, app_id)
    assert ref in g["text"] and "499912345678" not in g["text"]
    assert "guarantee" not in g["text"].lower() and "will not pay any fee" in g["text"]
    assert g["channel"] == "CPGRAMS" and "pgportal.gov.in" in g["url"]
    audit = " ".join(r["detail"] for r in db.q("select detail from audit where user_id=?", (uid,)))
    assert "499912345678" not in audit and "912345678901" not in audit


def _portal_page(browser):
    for c in browser.contexts:
        for pg in c.pages:
            try:
                if pg.evaluate("location.port") == "5077":
                    return pg
            except Exception:
                pass
    return None


def _connect(p):
    try:
        return p.chromium.connect_over_cdp(f"http://127.0.0.1:{CDP}")
    except Exception:
        return None


def test_stuck_application_is_detected(uid):
    from datetime import date
    db.x("insert into applications(user_id,scheme_id,status,fields,reference_no,portal_base) values(?,?,?,?,?,?)", (uid, "pm-kisan", "submitted", "{}", "R1", "https://x"))
    aid = db.q("select max(id) m from applications")[0]["m"]
    db.x("insert into status_events(application_id,user_id,status,ts) values(?,?,?,?)", (aid, uid, "submitted", "2026-10-01 10:00:00"))
    app = db.q("select * from applications where id=?", (aid,))[0]
    assert tracker.is_stuck(app, date(2026, 12, 18)) and not tracker.is_stuck(app, date(2026, 10, 20))
    assert tracker.explain(uid, aid)["state"] == "stuck"
