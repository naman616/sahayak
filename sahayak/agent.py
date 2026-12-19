"""The agent loop: plain Python, tool calling, step and cost caps, guardrails, audit log. No agent framework."""
import json
import re

from . import config, db, interview, llm as llm_mod, matcher, security, tools
from .llm import SYSTEM_PROMPT, _state_block

PROMISE = re.compile(
    r"[^.!?\n]*(\bguarantee[sd]?\b|\b100\s*%\s*(sure|certain|approval)|\bassured approval\b|\bwill (definitely|surely|certainly) (be )?(approved|get|receive)\b|"
    r"\byou (must|need to|have to|should) pay\b|\b(processing|registration|service|application|agent|facilitation) (fee|charge)s? of\b|"
    r"\b(send|transfer|deposit) (me |us |the )?(rs\.?|₹|money)\b)[^.!?\n]*[.!?]?", re.I)
SAFE_NOTE = "I cannot promise approval, and applications never need a fee or an agent."
CLAIM = re.compile(r"\b(you (are|'re) eligible|you qualify|qualif(y|ies) for|eligible for|are eligible)\b", re.I)
NEG = re.compile(r"\b(not|n't)\b|\bn't|नहीं|नाही", re.I)


def guard_text(text: str) -> str:
    """Hard rule: no promises of approval, no fee requests."""
    out = PROMISE.sub(" " + SAFE_NOTE + " ", text)
    return re.sub(rf"(?:\s*{re.escape(SAFE_NOTE)}\s*){{2,}}", " " + SAFE_NOTE + " ", out).strip()


def enforce_engine_truth(text: str, results: list[dict]) -> str:
    """If the LLM claims eligibility for a scheme the rules engine did not mark eligible, replace that sentence."""
    by = {r["scheme_id"]: r for r in results}
    sentences = re.split(r"(?<=[.!?\n])\s+", text)
    out = []
    for s in sentences:
        fixed = s
        if CLAIM.search(s) and not NEG.search(s):
            for r in by.values():
                key = {r["name"].lower(), r["scheme_id"].lower(), r["name"].split("(")[0].strip().lower()}
                if any(k in s.lower() for k in key) and r["status"] != "eligible":
                    fixed = f"{r['name']}: the rules engine says '{r['status'].replace('_', ' ')}'. {r['reason']}"
                    break
        out.append(fixed)
    return " ".join(out)


def _history(user_id: int, n=10) -> list[dict]:
    rows = db.q("select role,content from messages where user_id=? order by id desc limit ?", (user_id, n))
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def new_session(user_id: int) -> int:
    return db.x("insert into sessions(user_id) values(?)", (user_id,))


def run_turn(user_id: int, session_id: int, user_text: str, lang: str = "en", llm: llm_mod.LLM | None = None) -> dict:
    llm = llm or llm_mod.get_llm()
    ctx = tools.Ctx(user_id, session_id, lang)
    clean = security.mask_pii(user_text)  # nothing sensitive is stored in chat history or sent to the model
    db.audit(user_id, "user", "message", {"text": clean})
    hist = [m for m in _history(user_id) if m["content"]]
    db.x("insert into messages(user_id,role,content) values(?,?,?)", (user_id, "user", clean))
    profile = db.get_profile(user_id)
    docs = tools.user_doc_types(user_id)
    state = {"language": lang, "pending_field": profile.get("_pending"), "next_field": interview.next_field(profile, docs),
             "answered": security.mask_obj({k: v for k, v in profile.items() if not k.startswith("_")})}
    system = SYSTEM_PROMPT + "\n" + _state_block(state)
    messages = hist + [{"role": "user", "content": clean}]
    specs = [{k: t[k] for k in ("name", "description", "input_schema")} for t in tools.TOOLS]
    sess = db.q("select steps,cost_usd from sessions where id=?", (session_id,))[0]
    steps, cost = sess["steps"], sess["cost_usd"]
    turn_steps, final, asked, log = 0, "", None, []
    while True:
        if turn_steps >= config.MAX_STEPS_PER_TURN or steps >= config.MAX_STEPS_PER_SESSION or cost >= config.MAX_COST_USD:
            reason = "cost" if cost >= config.MAX_COST_USD else "steps"
            db.audit(user_id, "system", "cap_reached", {"reason": reason, "steps": steps, "cost_usd": round(cost, 4)})
            final = ("I have reached my safety limit for this session, so I am stopping here. "
                     "Your answers are saved. Please start a new chat to continue, or contact your local CSC / Setu centre.")
            break
        resp = llm.complete(system, messages, specs)
        cost += resp.cost()
        steps += 1
        turn_steps += 1
        if not resp.tool_calls:
            final = resp.text
            break
        messages.append({"role": "assistant", "content": ([{"type": "text", "text": resp.text}] if resp.text else []) +
                         [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.args} for c in resp.tool_calls]})
        results = []
        for c in resp.tool_calls:
            steps += 1
            turn_steps += 1
            out = tools.dispatch(ctx, c.name, c.args)
            log.append({"tool": c.name, "ok": out.get("ok", True)})
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(out, ensure_ascii=False, default=str)})
            if c.name == "ask_user" and out.get("ok"):
                asked = out
        messages.append({"role": "user", "content": results})
        if asked:  # the question goes to the user; the loop resumes on their next message
            final = (resp.text + "\n\n" if resp.text else "") + asked["question"]
            break
    profile = db.get_profile(user_id)
    results = matcher.match_all(profile, docs)
    final = guard_text(enforce_engine_truth(security.mask_pii(final), results))
    db.x("insert into messages(user_id,role,content) values(?,?,?)", (user_id, "assistant", final))
    db.x("update sessions set steps=?, cost_usd=? where id=?", (steps, cost, session_id))
    db.audit(user_id, "agent", "turn_done", {"steps": turn_steps, "session_steps": steps, "cost_usd": round(cost, 5), "provider": llm.name})
    return {"text": final, "pending_field": profile.get("_pending"), "tool_log": log, "steps": steps, "cost_usd": cost,
            "done": interview.next_field(profile, docs) is None}


def first_message(user_id: int, session_id: int, lang: str, llm=None) -> dict:
    """Greeting plus the first question (the user has not typed anything yet)."""
    profile = db.get_profile(user_id)
    if profile.get("_pending") or not interview.next_field(profile, tools.user_doc_types(user_id)):
        return {"text": "", "pending_field": profile.get("_pending")}
    r = run_turn(user_id, session_id, "(start)", lang, llm)
    return r
