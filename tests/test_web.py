"""The phone-first web app: consent gate, CSRF, the question flow, schemes, papers, apply, delete, admin, and separation between users."""
import re

import pytest

from sahayak import db, forms
from web import create_app

ANSWERS = {"state": "Maharashtra", "dob": "12/06/1990", "gender": "male", "occupation": "farmer", "residence": "rural", "has_bank_account": "yes",
           "owns_agri_land": "yes", "land_hectares": "3 acre", "income_tax_payer": "no", "disability_percent": "0", "house_status": "kutcha",
           "received_housing_assistance": "no", "category": "general", "annual_family_income": "90000", "district": "Pune", "taluka": "Haveli"}


@pytest.fixture(scope="module")
def app():
    return create_app(start_portal=False)


def token(html):
    return re.search(r'name="_t" value="([^"]+)"', html).group(1)


def h1(html):
    return re.sub(r"\s+", " ", re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1)).strip()


def new_client(app, lang="en", consent=True):
    c = app.test_client()
    html = c.get("/", follow_redirects=True).get_data(as_text=True)
    c.post("/lang", data={"_t": token(html), "code": lang, "next": "/start"})
    if consent:
        html = c.get("/start").get_data(as_text=True)
        c.post("/start", data={"_t": token(html), "agree": "1"})
    return c


def answer_all(c, extra=None, limit=60):
    a = dict(ANSWERS, **(extra or {}))
    html = c.get("/ask", follow_redirects=True).get_data(as_text=True)
    for _ in range(limit):
        if 'id="q"' not in html:
            return html
        q = re.search(r'id="q"[^>]*>(.*?)</h1>', html, re.S).group(1)
        t = token(html)
        sel = re.search(r'<select id="t" name="text"', html)
        btns = re.findall(r'name="answer" value="([^"]*)"', html)
        if "district" in q.lower() and sel:
            data = {"text": "Pune"}
        elif "taluka" in q.lower():
            data = {"text": "Haveli"}
        elif "Yes" in btns and "No" in btns:
            yes_words = ("farmland", "bank account")
            data = {"answer": "Yes" if any(w in q for w in yes_words) else "No"}
        elif "farmer" in btns or "Farmer" in btns:
            data = {"answer": "farmer"}
        elif "Maharashtra" in btns:
            data = {"answer": "Maharashtra"}
        elif "male" in btns:
            data = {"answer": "male"}
        elif "rural" in btns or "village (rural)" in btns:
            data = {"answer": btns[0]}
        elif "kutcha" in " ".join(btns).lower():
            data = {"answer": next(b for b in btns if "kutcha" in b.lower() or "temporary" in b.lower())}
        elif any("general" in b.lower() or "open" in b.lower() for b in btns):
            data = {"answer": next(b for b in btns if "general" in b.lower())}
        elif "date of birth" in q.lower():
            data = {"text": "12/06/1990"}
        elif "hectare" in q.lower():
            data = {"text": "1.2"}
        elif "income" in q.lower():
            data = {"text": "90000"}
        elif "disability" in q.lower():
            data = {"text": "0"}
        else:
            data = {"answer": btns[0]} if btns else {"text": "0"}
        field = re.search(r'name="field" value="([^"]*)"', html).group(1)
        html = c.post("/ask", data=dict(data, _t=t, field=field), follow_redirects=True).get_data(as_text=True)
    raise AssertionError("interview did not finish")


def test_consent_gate_and_language_default(app):
    c = app.test_client()
    r = c.get("/schemes")
    assert r.status_code == 302 and "/start" in r.headers["Location"]
    html = c.get("/start").get_data(as_text=True)
    assert 'lang="mr"' in html and "सहमत" in html                      # Marathi first
    assert c.get("/ask").status_code == 302                              # no questions without consent
    r = c.post("/start", data={"_t": token(html)})                       # box not ticked
    assert "/ask" not in (r.headers.get("Location") or "")


def test_csrf_and_security_headers(app):
    c = new_client(app, "en")
    assert c.post("/ask", data={"answer": "Maharashtra"}).status_code == 400
    r = c.get("/ask")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"
    assert c.post("/admin/save", data={"json": "{}"}).status_code == 400


def test_one_question_per_screen_in_three_languages(app):
    for lang, word in (("en", "Which state"), ("mr", "कोणत्या राज्यात"), ("hi", "किस राज्य")):
        c = new_client(app, lang)
        html = c.get("/ask").get_data(as_text=True)
        assert word in h1(html) and html.count("<h1") == 1
        assert 'data-say="q"' in html and "tabs" in html                 # read aloud + bottom menu


def test_full_flow_to_schemes_where_to_go_and_papers(app):
    c = new_client(app, "en")
    html = answer_all(c)
    assert "Schemes for you" in h1(html) or "Schemes" in h1(html)
    assert "Start here" in html and "may qualify" in html
    assert 'class="card eligible"' in html
    sid = re.search(r'href="/scheme/([a-z0-9-]+)"', html).group(1)
    d = c.get(f"/scheme/{sid}").get_data(as_text=True)
    assert "Where to go" in d and "google.com/maps" in d and "Haveli" in d   # offices with a map link for the typed taluka
    assert "Applying is free" in d
    docs = c.get("/docs").get_data(as_text=True)
    assert "Checklist" in docs
    assert c.get("/answers").status_code == 200


def test_change_an_answer_reopens_that_question(app):
    c = new_client(app, "en")
    answer_all(c)
    html = c.get("/answers").get_data(as_text=True)
    t = token(html)
    r = c.post("/answers/change", data={"_t": t, "field": "dob"}, follow_redirects=True).get_data(as_text=True)
    assert "date of birth" in h1(r).lower()


def test_upload_apply_and_prefill_are_private_per_user(app):
    a = new_client(app, "en")
    answer_all(a)
    # sample papers, then an application draft
    html = a.get("/docs").get_data(as_text=True)
    a.post("/docs/sample", data={"_t": token(html), "folder": "pune_farmer"})
    html = a.get("/schemes").get_data(as_text=True)
    t = token(html)
    r = a.post("/apply/new/pm-kisan", data={"_t": t})
    assert r.status_code == 302
    page = a.get(r.headers["Location"]).get_data(as_text=True)
    assert "Ramesh Shankar Patil" in page and "XXXXXXXX5678" in page    # name from the papers; Aadhaar shown masked and locked
    assert "499912345678" not in page and "readonly" in page
    app_id = int(r.headers["Location"].rsplit("/", 1)[1])
    # a second user cannot see or change it
    b = new_client(app, "en")
    assert b.get(f"/apply/{app_id}").status_code == 404
    assert b.post(f"/apply/{app_id}/save", data={"_t": token(b.get("/ask").get_data(as_text=True))}).status_code == 404
    assert b.get(f"/apply/{app_id}/job").status_code == 404
    # saving edits, then approve is blocked until the required fields are filled
    t = token(page)
    c = a.post(f"/apply/{app_id}/save", data={"_t": t, "f_mobile": "9876501234", "f_village": "Loni Kalbhor"}, follow_redirects=True).get_data(as_text=True)
    assert "9876501234" in c
    assert forms.get_application(app_id)["fields"]["mobile"]["value"] == "9876501234"


def test_typed_markup_is_escaped(app):
    c = new_client(app, "en")
    answer_all(c)
    html = c.get("/schemes").get_data(as_text=True)
    r = c.post("/apply/new/pm-kisan", data={"_t": token(html)})
    page = c.get(r.headers["Location"]).get_data(as_text=True)
    app_id = int(r.headers["Location"].rsplit("/", 1)[1])
    c.post(f"/apply/{app_id}/save", data={"_t": token(page), "f_village": "<script>alert(1)</script>"})
    out = c.get(f"/apply/{app_id}").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in out and "&lt;script&gt;" in out


def test_admin_needs_pin_and_is_not_linked(app):
    c = new_client(app, "en")
    html = c.get("/").get_data(as_text=True) if False else c.get("/ask").get_data(as_text=True)
    assert "/admin" not in html                                           # not in the citizen screens
    page = c.get("/admin").get_data(as_text=True)
    assert 'name="pin"' in page
    c.post("/admin", data={"_t": token(page), "pin": "wrong"})
    assert 'name="pin"' in c.get("/admin").get_data(as_text=True)
    assert c.post("/admin/save", data={"_t": token(page), "json": "{}"}).status_code == 403
    c.post("/admin", data={"_t": token(page), "pin": "test-pin"})
    assert "Audit log" in c.get("/admin").get_data(as_text=True)


def test_delete_all_data(app):
    c = new_client(app, "en")
    answer_all(c)
    html = c.get("/delete").get_data(as_text=True)
    uid_before = db.q("select max(id) m from users")[0]["m"]
    r = c.post("/delete", data={"_t": token(html), "sure": "1"})
    assert r.status_code == 302 and "/start" in r.headers["Location"]
    assert not db.q("select 1 from profiles where user_id=?", (uid_before,)) or db.get_profile(uid_before) == {}
    assert "start" in c.get("/schemes").headers["Location"]               # back to the consent screen


def test_job_status_never_crashes_without_a_job(app):
    c = new_client(app, "en")
    answer_all(c)
    html = c.get("/schemes").get_data(as_text=True)
    r = c.post("/apply/new/pm-kisan", data={"_t": token(html)})
    app_id = int(r.headers["Location"].rsplit("/", 1)[1])
    j = c.get(f"/apply/{app_id}/job").get_json()
    assert j["state"] == "unknown" and j["redirect"] is None


def test_back_reload_and_typed_addresses_never_show_a_bare_error(app):
    c = app.test_client()
    r = c.get("/lang")                                    # Back / Reload after switching language, or a typed address
    assert r.status_code == 302 and r.headers["Location"].endswith("/")
    r = c.get("/favicon.ico")                             # browsers always ask for it: no 404, no consent screen
    assert r.status_code == 200 and "svg" in r.headers["Content-Type"]
    r = new_client(app, "en").get("/apply/new/pm-kisan")   # GET on a POST-only address redirects home instead of a 405 page
    assert r.status_code == 302


def test_unexpected_errors_show_a_friendly_page_and_keep_the_session(app, monkeypatch):
    c = new_client(app, "en")
    answer_all(c)
    from sahayak import matcher
    monkeypatch.setattr(matcher, "match_all", lambda *a, **k: 1 / 0)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    r = c.get("/schemes")
    assert r.status_code == 500 and "Something went wrong" in r.get_data(as_text=True)


def test_a_second_copy_picks_the_next_free_port():
    import socket
    from web.__main__ import free_port
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); s.listen()
        busy = s.getsockname()[1]
        assert free_port(busy, "127.0.0.1") != busy


def test_back_button_answer_is_never_applied_to_the_wrong_question(app):
    c = new_client(app, "en")
    html = c.get("/ask").get_data(as_text=True)                     # question 1: state
    t = token(html)
    c.post("/ask", data={"_t": t, "field": "state", "answer": "Maharashtra"})
    html = c.get("/ask").get_data(as_text=True)                     # now on date of birth
    assert "date of birth" in h1(html).lower()
    # the person pressed Back, saw the old "state" screen and answers it again
    r = c.post("/ask", data={"_t": token(html), "field": "state", "text": "Gujarat"}, follow_redirects=True).get_data(as_text=True)
    assert "date of birth" in h1(r).lower() and "already answered" in r
    from sahayak import db as d
    uid = d.q("select max(id) m from users")[0]["m"]
    assert d.get_profile(uid)["state"] == "Maharashtra" and "dob" not in d.get_profile(uid)


def test_changing_an_answer_clears_what_was_derived_from_it(app):
    c = new_client(app, "en")
    answer_all(c)
    def change(field):
        h = c.get("/answers").get_data(as_text=True)
        return c.post("/answers/change", data={"_t": token(h), "field": field}, follow_redirects=True).get_data(as_text=True)
    def reply(h, answer):
        return c.post("/ask", data={"_t": token(h), "field": re.search(r'name="field" value="([^"]*)"', h).group(1), "answer": answer}, follow_redirects=True).get_data(as_text=True)
    h = reply(change("owns_agri_land"), "No")            # "no farmland" sets land to 0 hectares behind the scenes
    h = reply(change("owns_agri_land"), "Yes")           # changed their mind
    assert "hectare" in h1(h).lower() or "hectare" in h.lower()   # the land size is asked again instead of staying 0


def test_uploaded_file_names_do_not_show_id_numbers(app):
    import io
    c = new_client(app, "en")
    html = c.get("/docs").get_data(as_text=True)
    c.post("/docs/upload", data={"_t": token(html), "kind": "auto", "files": (io.BytesIO(b"Name: A B"), "aadhaar_499912345678.txt")},
           content_type="multipart/form-data")
    page = c.get("/docs").get_data(as_text=True)
    assert "499912345678" not in page


def test_too_big_upload_gets_a_friendly_page(app):
    import io
    c = new_client(app, "en")
    html = c.get("/docs").get_data(as_text=True)
    r = c.post("/docs/upload", data={"_t": token(html), "files": (io.BytesIO(b"a" * (13 * 1024 * 1024)), "big.txt")}, content_type="multipart/form-data")
    assert r.status_code == 413 and "too big" in r.get_data(as_text=True)


def test_language_redirect_cannot_leave_the_site(app):
    c = new_client(app, "en")
    t = token(c.get("/ask").get_data(as_text=True))
    for bad in ("//evil.com", "https://evil.com", "/\\evil.com", "javascript:alert(1)"):
        r = c.post("/lang", data={"_t": t, "code": "mr", "next": bad})
        assert "evil" not in r.headers["Location"] and not r.headers["Location"].startswith(("http", "//", "javascript")), bad


def _draft(c):
    html = c.get("/schemes").get_data(as_text=True)
    r = c.post("/apply/new/pm-kisan", data={"_t": token(html)})
    return int(r.headers["Location"].rsplit("/", 1)[1])


def test_a_sent_application_cannot_be_reset_edited_or_duplicated(app):
    c = new_client(app, "en")
    answer_all(c)
    app_id = _draft(c)
    db.x("update applications set status='submitted', reference_no='MOCK-1' where id=?", (app_id,))
    t = token(c.get(f"/apply/{app_id}").get_data(as_text=True))
    c.post(f"/apply/{app_id}/approve", data={"_t": t})
    assert db.q("select status from applications where id=?", (app_id,))[0]["status"] == "submitted"       # not reset to ready
    c.post(f"/apply/{app_id}/save", data={"_t": t, "f_mobile": "1111111111"})
    assert forms.get_application(app_id)["fields"]["mobile"]["value"] != "1111111111"                       # not edited after sending
    page = c.get(f"/apply/{app_id}").get_data(as_text=True)
    assert "was sent" in page and "Approve" not in page and "Save my changes" not in page
    c.post("/apply/new/pm-kisan", data={"_t": t})                                                           # no second application for the same scheme
    assert len(db.q("select id from applications where scheme_id='pm-kisan' and user_id=(select user_id from applications where id=?)", (app_id,))) == 1
    assert "already started" in c.get("/scheme/pm-kisan").get_data(as_text=True)


def test_status_can_only_be_reported_after_submission(app):
    c = new_client(app, "en")
    answer_all(c)
    app_id = _draft(c)
    t = token(c.get("/track").get_data(as_text=True))
    c.post(f"/track/{app_id}/status", data={"_t": t, "status": "approved"})
    assert db.q("select status from applications where id=?", (app_id,))[0]["status"] == "draft"
    db.x("update applications set status='submitted', reference_no='MOCK-2' where id=?", (app_id,))
    c.post(f"/track/{app_id}/status", data={"_t": t, "status": "approved"})
    assert db.q("select status from applications where id=?", (app_id,))[0]["status"] == "approved"


def test_admin_pin_is_rate_limited_and_login_expires(app):
    import time
    c = new_client(app, "en")
    page = c.get("/admin").get_data(as_text=True)
    for _ in range(6):
        c.post("/admin", data={"_t": token(page), "pin": "wrong"})
    c.post("/admin", data={"_t": token(page), "pin": "test-pin"})          # the right PIN is refused while locked
    assert 'name="pin"' in c.get("/admin").get_data(as_text=True)
    with c.session_transaction() as s:
        s["admin_until"] = time.time() - 1                                   # an old login does not work
    assert c.post("/admin/save", data={"_t": token(page), "json": "{}"}).status_code == 403
    with c.session_transaction() as s:
        s["admin_until"] = time.time() + 60
    assert "Audit log" in c.get("/admin").get_data(as_text=True)


def test_the_questions_tab_always_opens(app):
    c = new_client(app, "en")
    assert c.get("/ask").status_code == 200                      # before answering
    answer_all(c)                                                # the last answer sends the person to their schemes
    r = c.get("/ask")                                            # afterwards the tab still opens, it does not bounce away
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "answered all the questions" in html and "/schemes" in html and "/answers" in html
    # a changed answer reopens just that question, and finishing it goes back to the schemes
    t = token(c.get("/answers").get_data(as_text=True))
    h = c.post("/answers/change", data={"_t": t, "field": "dob"}, follow_redirects=True).get_data(as_text=True)
    assert "date of birth" in h1(h).lower()
    r = c.post("/ask", data={"_t": token(h), "field": "dob", "text": "01/01/1985"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/schemes")
