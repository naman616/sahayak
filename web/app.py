"""Sahayak web app: plain server-rendered pages for phones. Flask + Jinja, no build step, no framework on the client.

All decisions come from the same engine as before (rules engine, agent loop, forms, tracker). This file only draws
screens and moves data between them.
"""
import json
import re
import secrets
import time
from datetime import timedelta
from pathlib import Path

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from markupsafe import Markup

from sahayak import agent, config, db, documents, forms, interview, matcher, places, portal_ctl, schemes, security, tools, tracker

LANGS = [("mr", "मराठी"), ("hi", "हिन्दी"), ("en", "English")]
SPEECH = {"mr": "mr-IN", "hi": "hi-IN", "en": "en-IN"}
STATUS_TEXT = {
    "eligible": ("Eligible", "पात्र", "पात्र"),
    "need_more_info": ("Need more answers", "अजून माहिती हवी", "और जानकारी चाहिए"),
    "not_eligible": ("Not eligible", "पात्र नाही", "पात्र नहीं"),
    "unverified": ("Not checked yet", "तपासलेले नाही", "जाँचा नहीं गया"),
}
STATUS_NAMES = {"submitted": ("Submitted", "सादर केला", "जमा किया"), "under_review": ("Under review", "तपासणीत", "जाँच में"),
                "query_raised": ("Office asked a question", "कार्यालयाने प्रश्न विचारला", "कार्यालय ने सवाल पूछा"),
                "approved": ("Approved", "मंजूर", "स्वीकृत"), "rejected": ("Rejected", "नामंजूर", "अस्वीकृत"),
                "draft": ("Draft", "मसुदा", "मसौदा"), "ready": ("Ready to fill", "भरायला तयार", "भरने को तैयार"),
                "filling": ("Filling", "भरणे सुरू", "भरा जा रहा है")}
SOURCE_TEXT = {forms.SRC_DOC: ("From your document", "तुमच्या कागदपत्रावरून", "आपके दस्तावेज़ से"),
               forms.SRC_ANS: ("From your answers", "तुमच्या उत्तरांवरून", "आपके जवाबों से"),
               forms.SRC_USER: ("You typed this", "तुम्ही लिहिले", "आपने लिखा"),
               forms.SRC_NONE: ("Not found: please enter it", "सापडले नाही: कृपया लिहा", "नहीं मिला: कृपया लिखें")}
OLD_DISTRICTS = {"Aurangabad", "Osmanabad", "Ahmednagar", "Mumbai"}
NAV = [("ask", "Questions", "प्रश्न", "सवाल",
        '<path d="M9 9a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.2-1.5 2.4"/><circle cx="12" cy="18" r=".6"/><circle cx="12" cy="12" r="10"/>'),
       ("schemes", "Schemes", "योजना", "योजनाएँ", '<path d="M4 5h16M4 12h16M4 19h16"/>'),
       ("docs", "Papers", "कागदपत्रे", "दस्तावेज़", '<path d="M6 2h9l5 5v15H6z"/><path d="M14 2v6h6M9 13h7M9 17h7"/>'),
       ("apply", "Apply", "अर्ज", "आवेदन", '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>'),
       ("track", "Status", "स्थिती", "स्थिति", '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>')]


def create_app(start_portal: bool = True) -> Flask:
    config.ensure_dirs()
    db.init()
    schemes.seed()
    app = Flask(__name__)
    secret = config.DATA_DIR / ".flask_secret"
    if not secret.exists():
        secret.write_text(secrets.token_hex(32))
    app.secret_key = secret.read_text().strip()
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=12 * 1024 * 1024,
                      PERMANENT_SESSION_LIFETIME=timedelta(days=60))
    if start_portal:
        portal_ctl.ensure_portal()

    # ------------------------------------------------------------ per request
    @app.before_request
    def load_user():
        if request.endpoint in (None, "static", "favicon"):
            return
        uid = session.get("uid")
        if not uid or not db.q("select 1 from users where id=?", (uid,)):
            uid = db.new_user("mr")
            session.clear()
            session.update(uid=uid, sid=agent.new_session(uid), csrf=secrets.token_hex(16))
            session.permanent = True
        if not db.q("select 1 from sessions where id=?", (session.get("sid"),)):
            session["sid"] = agent.new_session(uid)
        g.uid, g.sid = uid, session["sid"]
        g.lang = db.q("select language from users where id=?", (uid,))[0]["language"]
        if request.method == "POST" and not secrets.compare_digest(request.form.get("_t", ""), session.get("csrf", "-")):
            abort(400)
        if request.endpoint not in ("start", "set_lang") and not security.has_consent(uid):
            return redirect(url_for("start"))

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    app.jinja_env.filters["safe_url"] = lambda u: u if re.match(r"https?://", u or "") else "#"

    @app.context_processor
    def helpers():
        lang = getattr(g, "lang", "mr")
        i = {"en": 0, "mr": 1, "hi": 2}[lang]

        def L(en, mr=None, hi=None):
            return (en, mr or en, hi or mr or en)[i]

        return dict(L=L, lang=lang, langs=LANGS, nav=NAV, speech=SPEECH[lang],
                    csrf=lambda: Markup(f'<input type="hidden" name="_t" value="{session.get("csrf", "")}">'),
                    SL=lambda k: STATUS_TEXT[k][i], SN=lambda k: STATUS_NAMES.get(k, (k.replace("_", " "),) * 3)[i],
                    ST=lambda k: SOURCE_TEXT.get(k, (k,) * 3)[i], doclabel=documents.label)

    def page(tpl, active, **kw):
        return render_template(tpl, active=active, **kw)

    def profile():
        return db.get_profile(g.uid)

    def results():
        return matcher.match_all(profile(), tools.user_doc_types(g.uid))

    ACTIVE = ("draft", "ready", "filling", "submitted", "under_review", "query_raised", "approved")

    def active_apps():
        """scheme id -> application id, for applications that are still going (a rejected one may be re-applied)."""
        return {a["scheme_id"]: a["id"] for a in db.q("select id,scheme_id,status from applications where user_id=? order by id", (g.uid,)) if a["status"] in ACTIVE}

    def own_application(app_id):
        rows = db.q("select * from applications where id=? and user_id=?", (app_id, g.uid))
        if not rows:
            abort(404)
        return rows[0]

    # ------------------------------------------------------------ start, language, home
    @app.route("/start", methods=["GET", "POST"])
    def start():
        if request.method == "POST":
            if request.form.get("agree") == "1":
                security.give_consent(g.uid)
                return redirect(url_for("ask"))
            flash(("bad", "Tick the box to continue.", "पुढे जाण्यासाठी चौकटीत खूण करा.", "आगे बढ़ने के लिए बॉक्स चुनें।"))
        return page("start.html", None, consent=security.CONSENT_TEXT.get(g.lang, security.CONSENT_TEXT["en"]))

    @app.route("/lang", methods=["GET", "POST"])
    def set_lang():
        if request.method == "GET":  # Back / Reload / a typed address: nothing to change, just go home
            return redirect(url_for("home"))
        code = request.form.get("code")
        if code in SPEECH:
            db.x("update users set language=? where id=?", (code, g.uid))
        nxt = request.form.get("next", "/")
        return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") and "\\" not in nxt else "/")

    @app.route("/favicon.ico")
    def favicon():
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#17684a"/>'
               '<path d="M9 17l5 5 10-12" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>')
        return svg, 200, {"Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=86400"}

    @app.route("/")
    def home():
        p = profile()
        if not all(f in p for f in interview.BASICS):
            return redirect(url_for("ask"))
        return redirect(url_for("schemes_page"))

    # ------------------------------------------------------------ questions
    def _answered_count():
        return len([m for m in db.q("select content from messages where user_id=? and role='user'", (g.uid,)) if m["content"] != "(start)"])

    @app.route("/ask", methods=["GET", "POST"])
    def ask():
        p = profile()
        if request.method == "POST":
            before = p.get("_pending")
            text = (request.form.get("answer") or request.form.get("text") or "").strip()
            if before and request.form.get("field") != before:
                # Back button or a second tab: this answer was for another question. Never apply it to the current one.
                flash(("warn", "That question was already answered. Here is the next one.", "त्या प्रश्नाचे उत्तर आधीच दिले आहे. हा पुढचा प्रश्न.",
                       "उस सवाल का जवाब पहले ही दिया जा चुका है। यह अगला सवाल है।"))
            elif before and text:
                agent.run_turn(g.uid, g.sid, text, g.lang)
                after = profile()
                if after.get("_pending") == before and before not in after:
                    flash(("bad", "I could not understand that. Please try again.", "हे समजले नाही. कृपया पुन्हा प्रयत्न करा.",
                           "यह समझ नहीं आया। कृपया फिर कोशिश करें।"))
                elif interview.next_field(after, tools.user_doc_types(g.uid)) is None:
                    return redirect(url_for("schemes_page"))   # that was the last question
            return redirect(url_for("ask"))
        docs = tools.user_doc_types(g.uid)
        pend = p.get("_pending")
        if not pend and interview.next_field(p, docs) is not None:
            agent.first_message(g.uid, g.sid, g.lang)
            p = profile()
            pend = p.get("_pending")
        if not pend:
            if interview.next_field(p, docs) is None:   # everything is answered: the tab still opens, with a way on
                return page("ask.html", "ask", field=None, finished=True, message="", n=0, pct=100, count=len([k for k in p if k in interview.FIELDS]))
            last = db.q("select content from messages where user_id=? and role='assistant' order by id desc limit 1", (g.uid,))
            return page("ask.html", "ask", field=None, message=last[0]["content"] if last else "", n=_answered_count() + 1, pct=100)
        spec = interview.FIELDS[pend]
        yes = {"en": "Yes", "hi": "हाँ", "mr": "होय"}[g.lang]
        no = {"en": "No", "hi": "नहीं", "mr": "नाही"}[g.lang]
        choices = [(v, interview.choice_label(v, g.lang)) for v in spec.get("options", {})]
        districts = sorted(d for d in interview.MH_DISTRICTS if d not in OLD_DISTRICTS) if (pend == "district" and p.get("state") == "Maharashtra") else []
        q = interview.question(pend, g.lang)
        n = _answered_count() + 1
        return page("ask.html", "ask", field=pend, spec=spec, question=q, long=len(q) > 110, yes=yes, no=no, choices=choices,
                    districts=districts, n=n, pct=min(95, int(n * 100 / 22)), can_see=all(f in p for f in interview.BASICS))

    @app.route("/answers")
    def answers():
        p = profile()
        rows = []
        for k, v in p.items():
            spec = interview.FIELDS.get(k)
            if not spec:
                continue
            q = interview.question(k, g.lang)
            shown = v
            if isinstance(v, bool):
                shown = {"en": ("Yes", "No"), "mr": ("होय", "नाही"), "hi": ("हाँ", "नहीं")}[g.lang][0 if v else 1]
            elif spec["type"] == "choice":
                shown = interview.choice_label(v, g.lang)
            rows.append({"field": k, "q": q if len(q) < 90 else q[:87] + "...", "value": shown})
        return page("answers.html", "ask", rows=rows)

    @app.post("/answers/change")
    def answer_change():
        field = request.form.get("field")
        p = profile()
        if field in interview.FIELDS and field in p:
            p.pop(field)
            for grp, members in interview.GROUPS.items():  # a changed group answer reopens its members too
                if field == grp:
                    for m in members:
                        p.pop(m, None)
            for derived in interview.DERIVED.get(field, []):  # e.g. "no farmland" had set land to 0 hectares
                p.pop(derived, None)
            p["_pending"] = field
            db.set_profile(g.uid, p)
            db.audit(g.uid, "user", "change_answer", {"field": field})
        return redirect(url_for("ask"))

    # ------------------------------------------------------------ schemes
    @app.route("/schemes")
    def schemes_page():
        p = profile()
        if not p.get("state"):
            return redirect(url_for("ask"))
        res = results()
        by = {k: [r for r in res if r["status"] == k] for k in STATUS_TEXT}
        show = request.args.get("show") or ("eligible" if by["eligible"] else "need_more_info" if by["need_more_info"] else "not_eligible")
        if show not in by:
            show = "eligible"
        conf = matcher.find_conflicts(res)
        names = {r["scheme_id"]: r["name"] for r in res}
        conflicts = [{"a": names[x["a"]], "b": names[x["b"]], "reason": x["reason"]} for x in conf]
        return page("schemes.html", "schemes", by=by, show=show, items=by[show], conflicts=conflicts, checked=config.today(),
                    unfinished=interview.next_field(p, tools.user_doc_types(g.uid)) is not None)

    @app.route("/scheme/<sid>")
    def scheme_page(sid):
        p = profile()
        r = next((x for x in results() if x["scheme_id"] == sid), None)
        if not r:
            abort(404)
        sc = schemes.get(sid)
        have = tools.user_doc_types(g.uid)
        return page("scheme.html", "schemes", r=r, steps=places.apply_steps(sc, have, documents.label, g.lang),
                    offices=places.where_to_go(sid, p.get("district"), p.get("taluka"), g.lang),
                    where=" ".join(x for x in (p.get("taluka") if p.get("taluka") != "-" else "", p.get("district") or "") if x),
                    docs_missing=[d for d in r["docs_required"] if d not in have], applied=active_apps().get(sid))

    # ------------------------------------------------------------ documents
    @app.route("/docs")
    def docs():
        res = results()
        elig = [r for r in res if r["status"] == "eligible"]
        ctx = tools.Ctx(g.uid)
        problems, checklist, plan = [], [], []
        if elig:
            problems = tools.dispatch(ctx, "validate_documents", {})["problems"]
            cl = tools.dispatch(ctx, "build_checklist", {})
            checklist, plan = cl["checklist"], cl["get_these_first"]
        samples = sorted(f.name for f in (config.ROOT / "sample_docs").iterdir() if f.is_dir() and f.name != "malicious")
        return page("docs.html", "docs", mine=tools._user_docs(g.uid), problems=problems, checklist=checklist, plan=plan,
                    kinds=list(documents.DOC_TYPES), samples=samples, has_elig=bool(elig))

    @app.post("/docs/upload")
    def docs_upload():
        kind = request.form.get("kind") or "auto"
        if kind != "auto" and kind not in documents.DOC_TYPES:
            kind = "auto"
        files = [f for f in request.files.getlist("files") if f.filename]
        if not files:
            flash(("warn", "Choose a file first.", "आधी फाइल निवडा.", "पहले फ़ाइल चुनें।"))
        for f in files:
            shown = security.mask_pii(Path(f.filename).name)
            r = tools.ingest_document(g.uid, Path(f.filename).name, f.read(), None if kind == "auto" else kind)
            if not r["ok"]:
                flash(("bad", f"{shown}: {r['error']}", f"{shown}: {r['error']}", f"{shown}: {r['error']}"))
            elif r["suspicious"]:
                flash(("warn", f"{shown}: has text that tries to give instructions. It was ignored.",
                       f"{shown}: यात सूचना देणारा मजकूर आहे. तो दुर्लक्षित केला.", f"{shown}: इसमें निर्देश देने वाला पाठ है। उसे अनदेखा किया।"))
            else:
                flash(("ok", f"{shown}: added as {documents.label(r['doc_type'])}.", f"{shown}: जोडले ({documents.label(r['doc_type'])}).",
                       f"{shown}: जोड़ा गया ({documents.label(r['doc_type'])})।"))
        return redirect(url_for("docs"))

    @app.post("/docs/sample")
    def docs_sample():
        folder = config.ROOT / "sample_docs" / Path(request.form.get("folder", "")).name
        if folder.is_dir() and folder.name != "malicious":
            for f in sorted(folder.glob("*.txt")):
                tools.ingest_document(g.uid, f.name, f.read_bytes())
        return redirect(url_for("docs"))

    @app.post("/docs/<int:doc_id>/remove")
    def docs_remove(doc_id):
        tools.remove_document(g.uid, doc_id)
        return redirect(url_for("docs"))

    # ------------------------------------------------------------ apply
    @app.route("/apply")
    def apply_list():
        drafts = db.q("select a.id,a.scheme_id,a.status from applications a where user_id=? and status in ('draft','ready','filling') order by id desc", (g.uid,))
        for d in drafts:
            d["name"] = schemes.get(d["scheme_id"])["name"]
        taken = active_apps()
        elig = [r for r in results() if r["status"] == "eligible" and r["scheme_id"] not in taken]
        return page("apply_list.html", "apply", drafts=drafts, elig=elig)

    @app.post("/apply/new/<sid>")
    def apply_new(sid):
        if not any(r["scheme_id"] == sid and r["status"] == "eligible" for r in results()):
            abort(400)
        if sid in active_apps():   # one application per scheme at a time: open the one that exists
            return redirect(url_for("apply_form", app_id=active_apps()[sid]) if db.q("select 1 from applications where id=? and status in ('draft','ready','filling')", (active_apps()[sid],)) else url_for("track"))
        return redirect(url_for("apply_form", app_id=forms.prefill(g.uid, sid)))

    @app.route("/apply/<int:app_id>")
    def apply_form(app_id):
        own_application(app_id)
        app_ = forms.get_application(app_id)
        sc = schemes.get(app_["scheme_id"])
        return page("apply.html", "apply", app=app_, sc=sc, missing=forms.missing_required(app_), job=session.get(f"job{app_id}"),
                    editable=app_["status"] in ("draft", "ready"))

    @app.post("/apply/<int:app_id>/save")
    def apply_save(app_id):
        own_application(app_id)
        app_ = forms.get_application(app_id)
        if app_["status"] not in ("draft", "ready"):
            return redirect(url_for("apply_form", app_id=app_id))
        for k, f in app_["fields"].items():
            if f.get("locked") or f"f_{k}" not in request.form:
                continue
            v = request.form[f"f_{k}"].strip()
            if v != (f["value"] or ""):
                forms.update_field(g.uid, app_id, k, v)
        return redirect(url_for("apply_form", app_id=app_id))

    @app.post("/apply/<int:app_id>/refresh")
    def apply_refresh(app_id):
        if own_application(app_id)["status"] in ("draft", "ready"):
            forms.prefill(g.uid, own_application(app_id)["scheme_id"])
        return redirect(url_for("apply_form", app_id=app_id))

    @app.post("/apply/<int:app_id>/approve")
    def apply_approve(app_id):
        own_application(app_id)
        try:
            forms.approve_for_filling(g.uid, app_id)
        except (ValueError, PermissionError) as e:
            flash(("bad", str(e), str(e), str(e)))
        return redirect(url_for("apply_form", app_id=app_id))

    @app.post("/apply/<int:app_id>/fill")
    def apply_fill(app_id):
        own_application(app_id)
        try:
            session[f"job{app_id}"] = forms.start_fill(g.uid, app_id)
        except ValueError as e:
            flash(("bad", str(e), str(e), str(e)))
        return redirect(url_for("apply_form", app_id=app_id))

    @app.route("/apply/<int:app_id>/job")
    def apply_job(app_id):
        own_application(app_id)
        job = session.get(f"job{app_id}")
        st = forms.job_status(job) if job else {"state": "unknown"}
        text = f"Browser: {st.get('state')}. {st.get('message', '')}"
        if st.get("state") == "waiting_for_login":
            text += " Log in on the portal window (demo / demo123 on the practice portal); the OTP and captcha are shown on its pages."
        if st.get("state") == "submitted":
            session.pop(f"job{app_id}", None)
        return jsonify(text=text, redirect=url_for("track") if st.get("state") == "submitted" else None, state=st.get("state"))

    # ------------------------------------------------------------ track
    @app.route("/track")
    def track():
        rows = db.q("select * from applications where user_id=? order by id desc", (g.uid,))
        items = []
        for a in rows:
            info = tracker.explain(g.uid, a["id"])
            items.append(dict(a=a, name=schemes.get(a["scheme_id"])["name"], info=info,
                              events=db.q("select ts,status,note from status_events where application_id=? order by id", (a["id"],)),
                              follow=db.q("select * from followups where application_id=? and done=0 order by due_date", (a["id"],)),
                              grievance=tracker.draft_grievance(g.uid, a["id"]) if request.args.get("g") == str(a["id"]) else None))
        return page("track.html", "track", items=items, due=tracker.due_followups(g.uid), portal=config.PORTAL_URL, checked=request.args.get("c"))

    @app.post("/track/<int:app_id>/check")
    def track_check(app_id):
        own_application(app_id)
        r = tools.dispatch(tools.Ctx(g.uid), "check_status", {"application_id": app_id})
        flash(("ok" if r.get("ok") else "warn", r.get("message") or f"Status: {r.get('status')}", r.get("message") or f"स्थिती: {r.get('status')}",
               r.get("message") or f"स्थिति: {r.get('status')}"))
        return redirect(url_for("track"))

    @app.post("/track/<int:app_id>/status")
    def track_status(app_id):
        new = request.form.get("status")
        if own_application(app_id)["reference_no"] and new in ("under_review", "query_raised", "approved", "rejected"):
            tracker.set_status(g.uid, app_id, new, "Reported by you")
        return redirect(url_for("track"))

    @app.post("/track/followup/<int:fid>/done")
    def track_followup(fid):
        db.x("update followups set done=1 where id=? and user_id=?", (fid, g.uid))
        return redirect(url_for("track"))

    # ------------------------------------------------------------ delete data
    @app.route("/delete", methods=["GET", "POST"])
    def delete():
        if request.method == "POST" and request.form.get("sure") == "1":
            security.delete_all_data(g.uid)
            session.clear()
            return redirect(url_for("start"))
        return page("delete.html", None)

    # ------------------------------------------------------------ admin (PIN; not linked from the citizen screens)
    tries: dict = {}   # address -> (wrong tries, first try); five wrong PINs lock that address for ten minutes

    def admin_ok():
        return session.get("admin_until", 0) > time.time()

    @app.route("/admin", methods=["GET", "POST"])
    def admin():
        if request.method == "POST" and request.form.get("pin") is not None:
            n, first = tries.get(request.remote_addr, (0, time.time()))
            if time.time() - first > 600:
                n, first = 0, time.time()
            if n >= 5:
                flash(("bad", "Too many wrong tries. Wait ten minutes.", "खूप चुकीचे प्रयत्न. दहा मिनिटे थांबा.", "बहुत गलत प्रयास। दस मिनट रुकें।"))
            elif secrets.compare_digest(request.form["pin"], config.admin_pin()):
                tries.pop(request.remote_addr, None)
                session["admin_until"] = time.time() + 1800   # thirty minutes, not the 60 days of a normal visit
            else:
                tries[request.remote_addr] = (n + 1, first)
                flash(("bad", "Wrong PIN.", "चुकीचा पिन.", "गलत पिन।"))
            return redirect(url_for("admin"))
        if not admin_ok():
            return page("admin.html", None, authed=False)
        all_s = schemes.all_active()
        sid = request.args.get("sid", "")
        base = schemes.get(sid) if sid else None
        return page("admin.html", None, authed=True, all_s=all_s, sid=sid, base=base,
                    text=json.dumps(base, indent=2, ensure_ascii=False) if base else "", history=schemes.history(sid) if base else [],
                    audit=db.q("select ts,user_id,actor,event,substr(detail,1,200) detail from audit order by id desc limit 60"))

    def _admin_only():
        if not admin_ok():
            abort(403)

    @app.post("/admin/save")
    def admin_save():
        _admin_only()
        try:
            v = schemes.save(json.loads(request.form["json"]), user="admin")
            flash(("ok", f"Saved version {v}.", f"Saved version {v}.", f"Saved version {v}."))
        except Exception as e:  # noqa: BLE001
            flash(("bad", f"Not saved: {e}", f"Not saved: {e}", f"Not saved: {e}"))
        return redirect(url_for("admin", sid=request.form.get("sid", "")))

    @app.post("/admin/verify")
    def admin_verify():
        _admin_only()
        sid = request.form.get("sid", "")
        try:
            v = schemes.mark_verified(sid, request.form.get("url", ""))
            flash(("ok", f"Version {v}: verified {config.today()}.", f"Version {v}: verified.", f"Version {v}: verified."))
        except Exception as e:  # noqa: BLE001
            flash(("bad", str(e), str(e), str(e)))
        return redirect(url_for("admin", sid=sid))

    @app.post("/admin/logout")
    def admin_logout():
        session.pop("admin_until", None)
        return redirect(url_for("admin"))

    @app.errorhandler(404)
    def not_found(_):
        return page("message.html", None, text=("Page not found.", "पान सापडले नाही.", "पृष्ठ नहीं मिला।")), 404

    @app.errorhandler(413)
    def too_big(_):
        return page("message.html", None, text=("That file is too big (limit 12 MB). Choose a smaller file.", "ती फाइल खूप मोठी आहे (मर्यादा 12 MB). लहान फाइल निवडा.",
                                                 "वह फ़ाइल बहुत बड़ी है (सीमा 12 MB)। छोटी फ़ाइल चुनें।")), 413

    @app.errorhandler(405)
    def wrong_method(_):
        return redirect(url_for("home"))

    @app.errorhandler(500)
    def server_error(e):
        app.logger.exception("unhandled error: %s", e)
        return page("message.html", None, text=("Something went wrong on our side. Your answers are saved. Please try again.",
                                                 "आमच्याकडून काहीतरी चूक झाली. तुमची उत्तरे जतन आहेत. कृपया पुन्हा प्रयत्न करा.",
                                                 "हमारी तरफ़ से कुछ गड़बड़ हुई। आपके जवाब सुरक्षित हैं। कृपया फिर कोशिश करें।")), 500

    @app.errorhandler(400)
    def bad_request(_):
        return page("message.html", None, text=("This page expired. Go back and try again.", "हे पान जुने झाले. मागे जाऊन पुन्हा प्रयत्न करा.",
                                                 "यह पृष्ठ पुराना हो गया। वापस जाकर फिर कोशिश करें।")), 400

    return app
