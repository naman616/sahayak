import json

from sahayak import db, security, tools
from sahayak.security import mask_obj, mask_pii


def test_aadhaar_variants_masked():
    for s in ["4999 1234 5678", "499912345678", "4999-1234-5678", "४९९९ १२३४ ५६७८"]:
        out = mask_pii(f"my aadhaar is {s} ok")
        assert "5678" in out and "4999" not in out and "1234" not in out.replace("5678", "")
        assert out.startswith("my aadhaar is XXXX XXXX")


def test_pan_and_account_masked():
    assert mask_pii("PAN ABCDE1234F") == "PAN XXXXXX234F"
    assert mask_pii("a/c 9123456789012") == "a/c XXXXXXXXX9012"
    assert mask_pii("a/c 912345678901").endswith("8901") and "9123" not in mask_pii("a/c 912345678901")
    assert "9123456789" not in mask_pii("acct 91234567890123")


def test_key_based_masking_and_nesting():
    o = mask_obj({"aadhaar_no": "4999 1234 5678", "n": [{"account_no": "123456789012345"}, "PAN: ABCDE1234F"]})
    s = json.dumps(o)
    assert "4999" not in s and "123456789012345" not in s and "ABCDE1" not in s


def test_ordinary_text_untouched():
    t = "Income Rs 150000 in year 2026, pincode 412201, 1.5 hectare"
    assert mask_pii(t) == t


def test_audit_log_never_stores_full_numbers(uid):
    db.audit(uid, "test", "x", {"msg": "aadhaar 499912345678 pan ABCDE1234F acct 912345678901"})
    row = db.q("select detail from audit where user_id=? order by id desc limit 1", (uid,))[0]["detail"]
    assert "499912345678" not in row and "ABCDE1234F" not in row and "912345678901" not in row


def test_tool_results_are_masked_before_the_llm_sees_them(uid):
    r = tools.ingest_document(uid, "aadhaar.txt", open("sample_docs/pune_farmer/aadhaar.txt", "rb").read())
    out = json.dumps(tools.dispatch(tools.Ctx(uid), "read_document", {"document_id": r["id"]}))
    assert "4999 1234 5678" not in out and "499912345678" not in out and "5678" in out


def test_chat_numbers_never_reach_history_or_profile(uid):
    from sahayak import agent
    sid = agent.new_session(uid)
    agent.run_turn(uid, sid, "my aadhaar is 4999 1234 5678", "en")
    hist = json.dumps(db.q("select content from messages where user_id=?", (uid,)))
    assert "4999 1234 5678" not in hist
    assert "4999" not in json.dumps(db.get_profile(uid))
