import json

from sahayak import agent, config, db, interview, llm, matcher, tools

ANSWERS = {"state": "Maharashtra", "dob": "12/06/1990", "gender": "male", "occupation": "farmer", "residence": "rural", "has_bank_account": "yes",
           "owns_agri_land": "yes", "land_hectares": "3 acre", "income_tax_payer": "no", "govt_service_or_pension_in_family": "no",
           "registered_professional": "no", "covered_other_pension": "no", "has_girl_child_under_10": "no", "house_status": "kutcha",
           "received_housing_assistance": "no", "secc_listed": "no", "studying_after_10th": "no", "wants_business_loan": "no",
           "wants_new_enterprise": "no", "district": "Pune", "taluka": "Haveli", "can_install_rooftop_solar": "no", "traditional_trade": "no",
           "girl_born_after_apr_2023": "no", "got_solar_subsidy": "no", "annual_family_income": "90000", "category": "general",
           "disability_percent": "0", "farm_water_no_power": "no", "grp_family": "no", "grp_plans": "no"}


def interview_all(uid, lang="en", answers=ANSWERS):
    sid = agent.new_session(uid)
    r = agent.first_message(uid, sid, lang)
    asked = []
    for _ in range(60):
        if r["done"]:
            break
        f = r["pending_field"]
        asked.append(f)
        r = agent.run_turn(uid, sid, answers[f], lang)
    return r, asked, sid


def test_full_mock_interview_as_pune_farmer(uid):
    r, asked, _ = interview_all(uid)
    assert r["done"]
    p = db.get_profile(uid)
    assert p["district"] == "Pune" and p["state"] == "Maharashtra" and p["land_hectares"] == 1.21
    assert p["taluka"] == "Haveli"
    elig = {x["scheme_id"] for x in matcher.match_all(p) if x["status"] == "eligible"}
    assert {"pm-kisan", "pmfby", "kcc", "pm-kmy", "pmay-g"} <= elig
    assert "ladki-bahin" not in elig and "pmuy" not in elig


def test_only_questions_that_matter_are_asked(uid):
    _, asked, _ = interview_all(uid)
    # category is asked: a kutcha-house farmer could be SC (Ramai Awas). These two are decided by earlier answers:
    assert "marital_status" not in asked and "pregnant_or_lactating" not in asked
    assert len(asked) == len(set(asked))
    assert asked[:4] == ["state", "dob", "gender", "occupation"]
    for f in asked:  # every question was needed: when asked, some verified scheme still depended on it
        assert f in interview.FIELDS


def test_grouped_questions_keep_it_short(uid):
    _, asked, _ = interview_all(uid)
    assert "grp_family" in asked and "grp_plans" in asked and len(asked) <= 20
    assert not set(interview.GROUPS["grp_family"] + interview.GROUPS["grp_plans"]) & set(asked)   # "no" answered all eight
    p = db.get_profile(uid)
    assert all(p[m] is False for g in interview.GROUPS.values() for m in g)


def test_group_yes_asks_each_part(uid):
    a = dict(ANSWERS, grp_family="yes", income_tax_payer="yes", govt_service_or_pension_in_family="no",
             registered_professional="no", covered_other_pension="no")
    _, asked, _ = interview_all(uid, answers=a)
    assert "grp_family" in asked and "income_tax_payer" in asked
    elig = {x["scheme_id"] for x in matcher.match_all(db.get_profile(uid)) if x["status"] == "eligible"}
    assert "pm-kisan" not in elig and "apy" not in elig        # a taxpaying family is still excluded


def test_hindi_and_marathi_interview(uid):
    from sahayak import db as d
    for lang, ans in (("hi", {"state": "महाराष्ट्र", "dob": "१२/०६/१९९०", "gender": "पुरुष", "occupation": "किसान"}),
                      ("mr", {"state": "महाराष्ट्र", "dob": "12/06/1990", "gender": "पुरुष", "occupation": "शेतकरी"})):
        u = d.db_user = db.new_user(lang)
        sid = agent.new_session(u)
        r = agent.first_message(u, sid, lang)
        assert r["text"] == interview.question("state", lang)
        for f in ("state", "dob", "gender", "occupation"):
            r = agent.run_turn(u, sid, ans[f], lang)
        p = db.get_profile(u)
        assert p["state"] == "Maharashtra" and p["gender"] == "male" and p["occupation"] == "farmer" and p["dob"] == "1990-06-12"


def test_bad_answer_is_re_asked(uid):
    sid = agent.new_session(uid)
    agent.first_message(uid, sid, "en")
    r = agent.run_turn(uid, sid, "banana", "en")
    assert r["pending_field"] == "state" and "could not understand" in r["text"].lower()
    assert "state" not in db.get_profile(uid)


def test_every_tool_call_is_audited(uid):
    interview_all(uid)
    ev = db.q("select event,detail from audit where user_id=?", (uid,))
    names = [json.loads(e["detail"]).get("tool") for e in ev if e["event"] == "tool_call"]
    assert "update_profile" in names and "ask_user" in names and "check_eligibility" in names
    assert any(e["event"] == "eligibility_decision" for e in ev)
    assert any(e["event"] == "turn_done" for e in ev)


def test_step_cap(uid, monkeypatch):
    sid = agent.new_session(uid)
    agent.first_message(uid, sid, "en")
    monkeypatch.setattr(config, "MAX_STEPS_PER_TURN", 1)
    r = agent.run_turn(uid, sid, "Maharashtra", "en")
    assert "safety limit" in r["text"]
    assert any(e["event"] == "cap_reached" for e in db.q("select event from audit where user_id=?", (uid,)))


def test_cost_cap(uid, monkeypatch):
    class Pricey(llm.MockLLM):
        def complete(self, *a):
            r = super().complete(*a)
            r.input_tokens = 1_000_000
            return r
    monkeypatch.setattr(config, "MAX_COST_USD", 0.01)
    sid = agent.new_session(uid)
    agent.run_turn(uid, sid, "hi", "en", llm=Pricey())
    r2 = agent.run_turn(uid, sid, "again", "en", llm=Pricey())
    assert "safety limit" in r2["text"]


def test_guardrails_block_promises_and_fees():
    for bad in ["Your approval is guaranteed.", "You must pay a processing fee of Rs 200 first.", "You will definitely be approved."]:
        assert "cannot promise" in agent.guard_text(bad)
    assert agent.guard_text("Applications are free: never pay anyone.") == "Applications are free: never pay anyone."


def test_prefill_refused_unless_eligible(uid):
    db.set_profile(uid, {"gender": "male", "dob": "1990-01-01"})
    out = tools.dispatch(tools.Ctx(uid), "prefill_form", {"scheme_id": "pmuy"})
    assert out["ok"] is False


def test_provider_swap_and_fallback(monkeypatch):
    assert llm.get_llm("mock").name == "mock"
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    assert llm.get_llm("anthropic").name == "mock"   # no key: still runs


def test_button_labels_parse_back_to_their_values():
    for lang in ("mr", "hi", "en"):
        for f, spec in interview.FIELDS.items():
            if spec["type"] == "choice":
                for val in spec["options"]:
                    assert interview.parse_answer(f, interview.choice_label(val, lang)) == val, (lang, f, val)
