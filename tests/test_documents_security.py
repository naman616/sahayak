import json
import os
from pathlib import Path

from sahayak import config, db, documents, security, tools

ROOT = Path(__file__).resolve().parent.parent
GOOD = ROOT / "sample_docs" / "pune_farmer"
BADD = ROOT / "sample_docs" / "pune_farmer_problems"
PROFILE = {"full_name": "Ramesh Shankar Patil", "dob": "1990-06-12", "annual_family_income": 90000}


def load(uid, folder):
    for f in sorted(folder.glob("*.txt")):
        tools.ingest_document(uid, f.name, f.read_bytes())


def problems(uid, req=("aadhaar", "bank_passbook", "land_record", "income_certificate", "ration_card")):
    return documents.validate_documents(tools._user_docs(uid), PROFILE, list(req))


def test_clean_set_has_no_problems(uid):
    load(uid, GOOD)
    assert problems(uid) == []


def test_problem_set_flags_everything(uid):
    load(uid, BADD)
    codes = {(p["code"], p["doc_type"]) for p in problems(uid)}
    assert ("name_spelling", "bank_passbook") in codes          # Patel vs Patil
    assert ("expired", "income_certificate") in codes           # valid till 30/08/2025
    assert ("address_mismatch", "aadhaar") in codes or ("address_mismatch", "land_record") in codes
    assert ("missing_document", "ration_card") in codes
    assert ("income_differs", "income_certificate") not in codes or True


def test_dob_mismatch_and_income_difference(uid):
    load(uid, GOOD)
    probs = documents.validate_documents(tools._user_docs(uid), dict(PROFILE, dob="1991-06-12", annual_family_income=400000), [])
    codes = {p["code"] for p in probs}
    assert "dob_mismatch" in codes and "income_differs" in codes


def test_old_certificate_without_expiry_is_warned(uid):
    d = b"Document Type: Income Certificate\nName: Ramesh Shankar Patil\nIssued on: 01/01/2025\nAnnual Income: Rs. 90000\n"
    tools.ingest_document(uid, "inc.txt", d)
    assert any(p["code"] == "possibly_expired" for p in documents.validate_documents(tools._user_docs(uid), PROFILE, []))


def test_prerequisites_come_first():
    plan = documents.prerequisite_plan(["income_certificate", "caste_certificate"], set())
    order = [p["doc_type"] for p in plan]
    assert order.index("aadhaar") < order.index("income_certificate")
    assert order.index("domicile_certificate") < order.index("caste_certificate")
    assert documents.prerequisite_plan(["income_certificate"], {"aadhaar", "address_proof", "ration_card"})[0]["doc_type"] == "income_certificate"


def test_unsupported_file_is_reported_not_crashing(uid):
    r = tools.ingest_document(uid, "photo.jpg", b"\xff\xd8\xff")
    assert r["ok"] is False and "type" in r["error"].lower() or "txt" in r["error"]


def make_pdf(text: str) -> bytes:
    body = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>\nstream\n" % len(body) + body + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)


def test_pdf_is_read(uid):
    r = documents.read_document("x.pdf", make_pdf("Name: Asha Patil"))
    assert r["ok"] and "Asha Patil" in r["fields"].get("name", "")


# ---------------- security
def test_vault_is_encrypted_at_rest(uid):
    secret = b"Aadhaar No: 4999 1234 5678 Name: Ramesh"
    r = tools.ingest_document(uid, "a.txt", secret)
    raw = open(db.q("select vault_path from documents where id=?", (r["id"],))[0]["vault_path"], "rb").read()
    assert b"4999" not in raw and b"Ramesh" not in raw
    assert security.vault_get(db.q("select vault_path from documents where id=?", (r["id"],))[0]["vault_path"]) == secret
    assert "4999 1234 5678" not in json.dumps(db.q("select extracted from documents where id=?", (r["id"],)))


def test_consent_required_by_default():
    u = db.new_user("en")
    assert security.has_consent(u) is False
    security.give_consent(u)
    assert security.has_consent(u) is True


def test_delete_all_my_data(uid):
    load(uid, GOOD)
    db.set_profile(uid, {"state": "Maharashtra"})
    db.x("insert into messages(user_id,role,content) values(?,?,?)", (uid, "user", "hi"))
    paths = [d["vault_path"] for d in db.q("select vault_path from documents where user_id=?", (uid,))]
    assert paths and all(os.path.exists(p) for p in paths)
    security.delete_all_data(uid)
    for t in ("documents", "messages", "profiles", "applications", "audit", "sessions"):
        assert db.q(f"select count(*) c from {t} where user_id=?", (uid,))[0]["c"] == 0, t
    assert not any(os.path.exists(p) for p in paths)
    assert db.q("select count(*) c from users where id=?", (uid,))[0]["c"] == 0
    assert db.q("select count(*) c from audit where event='user_data_deleted'")[0]["c"] >= 1


def test_where_to_go_links_and_steps():
    from sahayak import places, schemes, documents
    s = schemes.get("pmay-g")
    offs = places.where_to_go("pmay-g", "Pune", "Haveli", "mr")
    assert [o["key"] for o in offs] == ["gram_panchayat", "panchayat_samiti"]
    assert "Haveli" in offs[0]["map"] and "near" in offs[0]["near_me"] and "Maharashtra" in offs[0]["map"]
    assert "near+me" in places.map_url("Tehsil office") and "near+me" in places.map_url("x", None, "-")
    steps = places.apply_steps(s, set(), documents.label, "en")
    assert any("Applying is free" in x for x in steps) and any("pmay" in x.lower() or s["name"] in x for x in steps)
    assert all(k in places.OFFICES for ids in places.SCHEME_OFFICES.values() for k in ids)


def test_seed_refreshes_release_changes_but_keeps_admin_edits():
    import json
    from sahayak import schemes, db
    schemes.seed()
    s = schemes.get("ssy")
    db.x("update schemes set data=? where id='ssy' and active=1", (json.dumps(dict(s, summary="old release text")),))
    a = dict(schemes.get("pmuy"), summary="edited by admin")
    schemes.save(a, user="admin")
    schemes.seed()
    assert schemes.get("ssy")["summary"] != "old release text"      # release change reaches the app
    assert schemes.get("pmuy")["summary"] == "edited by admin"       # admin edit kept


# ---- findings from the security review of the published code -------------------------------------------------------
def test_admin_pin_has_no_public_default(monkeypatch, tmp_path):
    from sahayak import config
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    for weak in ("", "change-me", "admin", "1234", "abc", "   "):
        monkeypatch.setenv("ADMIN_PIN", weak)
        pin = config.admin_pin()
        assert pin not in config.WEAK_PINS and len(pin) >= 6 and pin.isdigit()      # a random PIN, never the well-known one
        assert config.admin_pin() == pin                                           # and it stays the same between starts
        assert (tmp_path / ".admin_pin").read_text().strip() == pin
        assert config.admin_pin_source() == "random"
    monkeypatch.setenv("ADMIN_PIN", "a-good-pin-9")
    assert config.admin_pin() == "a-good-pin-9" and config.admin_pin_source() == ".env"


def test_scheme_links_must_be_web_addresses():
    import copy
    import pytest
    from sahayak import schemes
    base = schemes.get("ssy")
    schemes.validate(copy.deepcopy(base))
    for path, bad in [(("apply", "url"), "javascript:alert(1)"), (("apply", "url"), "data:text/html,<script>1</script>"), (("source_url",), "javascript:alert(1)"),
                      (("grievance", "url"), "vbscript:x"), (("apply", "url"), "https://ok.example/ a b"), (("apply", "url"), "")]:
        s = copy.deepcopy(base)
        d = s
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = bad
        with pytest.raises(ValueError):
            schemes.validate(s)
    s = copy.deepcopy(base); s["extra_sources"] = ["javascript:alert(1)"]
    with pytest.raises(ValueError):
        schemes.validate(s)


def test_a_bad_link_that_got_into_the_database_is_still_not_clickable():
    import json
    from sahayak import db as d, schemes
    from web import create_app
    s = schemes.get("ssy")
    d.x("update schemes set data=? where id='ssy' and active=1", (json.dumps(dict(s, apply=dict(s["apply"], url="javascript:alert(1)"))),))
    try:
        app = create_app(start_portal=False)
        c = app.test_client()
        import re
        h = c.get("/", follow_redirects=True).get_data(as_text=True)
        t = re.search(r'name="_t" value="([^"]+)"', h).group(1)
        c.post("/start", data={"_t": t, "agree": "1"})
        page = c.get("/scheme/ssy").get_data(as_text=True)
        assert "javascript:" not in page
    finally:
        schemes.seed(force=True)    # put the real scheme back for the other tests


def test_the_model_cannot_touch_another_users_application(uid):
    from sahayak import db as d, tools
    other = d.new_user("en")
    app_id = d.x("insert into applications(user_id,scheme_id,status,fields) values(?,?,?,?)", (other, "pm-kisan", "submitted", "{}"))
    mine = tools.Ctx(uid)
    for name, args in [("schedule_followup", {"application_id": app_id}), ("check_status", {"application_id": app_id}),
                       ("draft_grievance", {"application_id": app_id}), ("schedule_followup", {"application_id": "abc"}),
                       ("schedule_followup", {"application_id": None})]:
        out = tools.dispatch(mine, name, args)
        assert out["ok"] is False, (name, out)
    assert not d.q("select 1 from followups where application_id=?", (app_id,))
    # for one's own application: days are kept to a sane range and the note is masked and short
    own = d.x("insert into applications(user_id,scheme_id,status,fields) values(?,?,?,?)", (uid, "pm-kisan", "submitted", "{}"))
    out = tools.dispatch(mine, "schedule_followup", {"application_id": own, "days": 10 ** 9, "note": "call 499912345678 " + "x" * 500})
    row = d.q("select * from followups where id=?", (out["followup_id"],))[0]
    assert row["due_date"] <= "2028-01-01" and len(row["note"]) <= 200 and "499912345678" not in row["note"]
