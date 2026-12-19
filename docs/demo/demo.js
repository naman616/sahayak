// Sahayak browser demo. The rules engine is the app's own Python code, run in this page by Pyodide.
// All text from the engine is put on the screen as text (never as HTML). Nothing is stored or sent anywhere.
(function () {
  "use strict";
  var PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/";
  var PYODIDE_SRI = "sha384-VR47TfKeAmT7vMej7bwOVg0tHTQLLGMSIpsXtFMCZG5OpKZSIXoSLtGY//qHcxc6";
  var SPEECH = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" };
  var NAMES = { mr: "मराठी", hi: "हिन्दी", en: "English" };
  var STATUS = {
    eligible: ["Eligible", "पात्र", "पात्र"], need_more_info: ["Need more answers", "अजून माहिती हवी", "और जानकारी चाहिए"],
    not_eligible: ["Not eligible", "पात्र नाही", "पात्र नहीं"], unverified: ["Not checked yet", "तपासलेले नाही", "जाँचा नहीं गया"]
  };
  var S = { lang: "mr", profile: {}, force: "", count: 0, demo: null, engine: "idle", error: "", filter: "", err: false };
  var main = document.getElementById("main");

  function L(en, mr, hi) { return S.lang === "en" ? en : S.lang === "mr" ? (mr || en) : (hi || mr || en); }
  function st(k) { return L.apply(null, STATUS[k]); }
  function safeUrl(u) { return /^https?:\/\//.test(u || "") ? u : "#"; }
  function h(tag, attrs) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "class") e.className = attrs[k]; else if (k === "text") e.textContent = attrs[k];
      else if (k === "on") Object.keys(attrs.on).forEach(function (ev) { e.addEventListener(ev, attrs.on[ev]); });
      else if (attrs[k] !== false && attrs[k] != null) e.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
    });
    for (var i = 2; i < arguments.length; i++) {
      var c = arguments[i]; if (c == null || c === false) continue;
      e.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    }
    return e;
  }
  function py(fn) { var a = [].slice.call(arguments, 1); return JSON.parse(S.demo[fn].apply(null, a)); }
  function pj() { return JSON.stringify(S.profile); }
  function go(hash) { if (location.hash === hash) route(); else location.hash = hash; }

  // ---------------------------------------------------------------- engine loading
  function loadEngine() {
    if (S.engine === "loading" || S.engine === "ready") return;
    S.engine = "loading"; S.error = ""; route();
    var s = document.createElement("script");
    s.src = PYODIDE_URL + "pyodide.js"; s.integrity = PYODIDE_SRI; s.crossOrigin = "anonymous";
    s.onload = function () {
      window.loadPyodide({ indexURL: PYODIDE_URL }).then(function (pyodide) {
        pyodide.runPython("import os\nos.environ['SAHAYAK_STATIC'] = '1'");
        return fetch("engine.zip").then(function (r) { if (!r.ok) throw new Error("engine.zip " + r.status); return r.arrayBuffer(); }).then(function (buf) {
          pyodide.unpackArchive(buf, "zip", { extractDir: "/home/pyodide" });
          pyodide.runPython("import sys\nif '/home/pyodide' not in sys.path: sys.path.insert(0, '/home/pyodide')\nimport sahayak.demo");
          S.demo = pyodide.pyimport("sahayak.demo"); S.engine = "ready"; go("#/ask");
        });
      }).catch(fail);
    };
    s.onerror = function () { fail(new Error("could not download the engine")); };
    document.head.appendChild(s);
  }
  function fail(e) { S.engine = "failed"; S.error = String(e && e.message || e); route(); }

  // ---------------------------------------------------------------- chrome
  function chrome() {
    var langs = document.getElementById("langs"); langs.textContent = "";
    Object.keys(NAMES).forEach(function (c) {
      langs.appendChild(h("button", { class: c === S.lang ? "on" : "", "aria-current": c === S.lang ? "true" : false, text: NAMES[c],
        on: { click: function () { S.lang = c; document.documentElement.lang = c; route(); } } }));
    });
    var tabs = document.getElementById("tabs"); tabs.textContent = "";
    var ready = S.engine === "ready";
    tabs.hidden = !ready;
    if (!ready) return;
    var cur = (location.hash.split("/")[1] || "ask");
    [["ask", L("Questions", "प्रश्न", "सवाल")], ["schemes", L("Schemes", "योजना", "योजनाएँ")], ["answers", L("My answers", "माझी उत्तरे", "मेरे जवाब")]].forEach(function (t) {
      tabs.appendChild(h("a", { href: "#/" + t[0], "aria-current": (cur === t[0] || (cur === "scheme" && t[0] === "schemes")) ? "page" : false, text: t[1] }));
    });
  }
  function show(nodes) {
    main.textContent = "";
    nodes.forEach(function (n) { if (n) main.appendChild(n); });
    chrome(); window.scrollTo(0, 0); main.focus({ preventScroll: true });
  }
  function note() {
    return h("p", { class: "demo-note", text: L("Demo: runs in your browser. Nothing you answer is saved or sent anywhere.",
      "डेमो: तुमच्या ब्राउझरमध्येच चालतो. तुम्ही दिलेले काहीही साठवले किंवा कुठे पाठवले जात नाही.", "डेमो: आपके ब्राउज़र में ही चलता है। आपके जवाब कहीं सहेजे या भेजे नहीं जाते।") });
  }

  // ---------------------------------------------------------------- views
  function intro() {
    var failed = S.engine === "failed", loading = S.engine === "loading";
    show([
      h("h1", { text: L("Try Sahayak in your browser", "सहायक तुमच्या ब्राउझरमध्ये वापरून पहा", "सहायक अपने ब्राउज़र में आज़माएँ") }),
      h("p", { text: L("Answer a few short questions and see which central and Maharashtra schemes you may qualify for, why, and where to go. This is the real rules engine of the app, running inside this page.",
        "काही छोटे प्रश्नांची उत्तरे द्या आणि तुम्ही कोणत्या केंद्र व महाराष्ट्र योजनांसाठी पात्र असू शकता, का, आणि कुठे जायचे ते पहा. हे अ‍ॅपचेच खरे नियम-इंजिन आहे, जे या पानातच चालते.",
        "कुछ छोटे सवालों के जवाब दें और देखें कि आप किन केंद्र और महाराष्ट्र योजनाओं के पात्र हो सकते हैं, क्यों, और कहाँ जाना है। यह ऐप का असली नियम-इंजन है, जो इसी पृष्ठ में चलता है।") }),
      h("ul", { class: "chk" },
        h("li", { text: L("Nothing you answer is saved or sent anywhere. Close the page and it is gone.", "तुम्ही दिलेले काहीही साठवले किंवा पाठवले जात नाही. पान बंद केले की सर्व जाते.", "आपके जवाब कहीं सहेजे या भेजे नहीं जाते। पृष्ठ बंद करते ही सब मिट जाता है.") }),
        h("li", { text: L("It downloads the engine once (about 4 MB).", "इंजिन एकदाच डाउनलोड होते (सुमारे 4 MB).", "इंजन एक बार डाउनलोड होता है (लगभग 4 MB).") }),
        h("li", { text: L("It cannot read papers, fill forms or track applications. For that, run the full app.", "कागदपत्रे वाचणे, फॉर्म भरणे आणि अर्ज ट्रॅक करणे यात नाही. त्यासाठी पूर्ण अ‍ॅप चालवा.", "यह दस्तावेज़ नहीं पढ़ता, फ़ॉर्म नहीं भरता और आवेदन ट्रैक नहीं करता। उसके लिए पूरा ऐप चलाएँ।") })),
      loading ? h("div", { role: "status" }, h("div", { class: "spin" }), h("p", { text: L("Loading the rules engine…", "नियम-इंजिन लोड होत आहे…", "नियम-इंजन लोड हो रहा है…") })) :
        h("button", { class: "big go", text: failed ? L("Try again", "पुन्हा प्रयत्न करा", "फिर कोशिश करें") : L("Start the questions", "प्रश्न सुरू करा", "सवाल शुरू करें"), on: { click: loadEngine } }),
      failed ? h("p", { class: "alert bad", role: "alert", text: L("The engine could not be loaded (" + S.error + "). Check your connection and try again, or run the app on your own computer.",
        "इंजिन लोड होऊ शकले नाही (" + S.error + "). कनेक्शन तपासा आणि पुन्हा प्रयत्न करा, किंवा अ‍ॅप स्वतःच्या संगणकावर चालवा.", "इंजन लोड नहीं हो सका (" + S.error + ")। कनेक्शन जाँचें और फिर कोशिश करें, या ऐप अपने कंप्यूटर पर चलाएँ।") }) : null,
      h("a", { class: "btn quiet", href: "../", text: L("Back to the project page", "प्रकल्पाच्या पानाकडे परत", "प्रोजेक्ट पृष्ठ पर वापस") })
    ]);
  }

  function ask() {
    var q = py("next_question", pj(), S.lang, S.force);
    if (q.done) return go("#/schemes");
    var pct = Math.min(95, Math.round((S.count + 1) * 100 / 22));
    var children = [
      h("div", { class: "progress", "aria-hidden": "true" }, h("i", { style: "transform: scaleX(" + (pct / 100) + ")" })),
      h("p", { class: "step", text: L("Question " + (S.count + 1), "प्रश्न " + (S.count + 1), "सवाल " + (S.count + 1)) }),
      S.err ? h("p", { class: "alert bad", role: "alert", text: L("I could not understand that. Please try again.", "हे समजले नाही. कृपया पुन्हा प्रयत्न करा.", "यह समझ नहीं आया। कृपया फिर कोशिश करें।") }) : null,
      h("h1", { class: "q" + (q.question.length > 110 ? " long" : ""), id: "q", "data-field": q.field, text: q.question }),
      speakButton()
    ];
    var ans = function (t) { return function () { submit(q.field, t); }; };
    if (q.type === "bool") {
      children.push(h("button", { class: "big go", text: L("Yes", "होय", "हाँ"), on: { click: ans(L("Yes", "होय", "हाँ")) } }),
        h("button", { class: "big", text: L("No", "नाही", "नहीं"), on: { click: ans(L("No", "नाही", "नहीं")) } }));
    } else if (q.type === "choice") {
      q.options.forEach(function (o) { children.push(h("button", { class: "big", text: o.label, on: { click: ans(o.label) } })); });
    } else if (q.type === "state") {
      children.push(h("button", { class: "big go", text: L("Maharashtra", "महाराष्ट्र"), on: { click: ans("Maharashtra") } }),
        textForm(L("Another state", "दुसरे राज्य", "दूसरा राज्य"), q, true));
    } else if (q.districts) {
      var sel = h("select", { id: "t", required: true }, h("option", { value: "", text: L("Choose", "निवडा", "चुनें") }));
      q.districts.forEach(function (d) { sel.appendChild(h("option", { text: d })); });
      children.push(h("form", { on: { submit: function (e) { e.preventDefault(); if (sel.value) submit(q.field, sel.value); } } },
        h("label", { for: "t", text: L("Choose your district", "तुमचा जिल्हा निवडा", "अपना जिला चुनें") }), sel,
        h("button", { class: "big go", text: L("Continue", "पुढे", "आगे") })));
    } else {
      children.push(textForm(L("Type your answer", "तुमचे उत्तर लिहा", "अपना उत्तर लिखें"), q, false));
      if (q.field === "taluka") children.push(h("button", { class: "big quiet", text: L("I am not sure. Skip", "माहीत नाही. वगळा", "पता नहीं। छोड़ें"), on: { click: ans("skip") } }));
    }
    var alt = h("div", { class: "alt" });
    if (q.basics && !S.force) {
      alt.appendChild(h("a", { class: "btn quiet", href: "#/schemes", text: L("See my schemes now", "आता माझ्या योजना पहा", "अभी मेरी योजनाएँ देखें") }));
      alt.appendChild(h("p", { class: "muted small", text: L("You can answer the rest later.", "उरलेले प्रश्न नंतर देता येतात.", "बाकी सवाल बाद में दे सकते हैं।") }));
    }
    alt.appendChild(note());
    children.push(alt);
    show(children);
    var t = document.getElementById("t"); if (t && t.tagName === "INPUT" && q.type !== "state") t.focus({ preventScroll: true });   // not on the state question: the keyboard would hide the Maharashtra button
  }
  function textForm(label, q, other) {
    var attrs = { id: "t", type: "text", required: true, autocomplete: "off" };
    if (q.type === "int") attrs.inputmode = "numeric";
    if (q.type === "date") attrs.placeholder = "DD/MM/YYYY";
    var input = h("input", attrs);
    return h("form", { class: other ? "alt" : "", on: { submit: function (e) { e.preventDefault(); if (input.value.trim()) submit(q.field, input.value.trim()); } } },
      h("label", { for: "t", class: other ? "" : "muted", text: label }), input, h("button", { class: other ? "big" : "big go", text: L("Continue", "पुढे", "आगे") }));
  }
  function speakButton() {
    var b = h("button", { type: "button", class: "say", on: { click: function () {
      var u = new SpeechSynthesisUtterance(document.getElementById("q").innerText); u.lang = SPEECH[S.lang];
      speechSynthesis.cancel(); speechSynthesis.speak(u); } } },
      L("Read aloud", "वाचून दाखवा", "पढ़कर सुनाएँ"));
    if (!("speechSynthesis" in window)) b.hidden = true;
    return b;
  }
  function submit(field, text) {
    var r = py("answer", pj(), field, text);
    if (!r.ok) { S.err = true; return ask(); }
    S.err = false; S.profile = r.profile; S.count++;
    var wasForced = !!S.force; S.force = "";
    if (wasForced) go("#/schemes"); else if (location.hash !== "#/ask") go("#/ask"); else ask();
  }

  function schemes() {
    if (!S.profile.state) return go("#/ask");
    var data = py("results", pj(), S.lang), by = {};
    Object.keys(STATUS).forEach(function (k) { by[k] = data.schemes.filter(function (s) { return s.status === k; }); });
    var order = ["eligible", "need_more_info", "not_eligible", "unverified"];
    var cur = S.filter && by[S.filter] && by[S.filter].length ? S.filter : (by.eligible.length ? "eligible" : by.need_more_info.length ? "need_more_info" : "not_eligible");
    var nodes = [h("h1", { text: L("Schemes for you", "तुमच्यासाठी योजना", "आपके लिए योजनाएँ") })];
    if (by.eligible.length) nodes.push(h("p", { class: "alert ok" },
      h("strong", { text: L("You may qualify for " + by.eligible.length + " schemes.", "तुम्ही " + by.eligible.length + " योजनांसाठी पात्र असू शकता.", "आप " + by.eligible.length + " योजनाओं के पात्र हो सकते हैं।") }),
      " " + L("They are listed best first. Start with the first one.", "सर्वोत्तम आधी दिल्या आहेत. पहिल्या योजनेपासून सुरुवात करा.", "सबसे अच्छी पहले हैं। पहली योजना से शुरू करें।")));
    if (data.more) nodes.push(h("p", { class: "alert warn" },
      L(by.need_more_info.length + " more schemes need a few more answers. ", "आणखी " + by.need_more_info.length + " योजनांसाठी काही उत्तरे हवी आहेत. ", by.need_more_info.length + " और योजनाओं के लिए कुछ जवाब चाहिए। "),
      h("a", { href: "#/ask" }, h("strong", { text: L("Continue the questions", "प्रश्न पुढे सुरू ठेवा", "सवाल जारी रखें") }))));
    var f = h("nav", { class: "filters", "aria-label": L("Filter", "गाळणी", "फ़िल्टर") });
    order.filter(function (k) { return by[k].length; }).forEach(function (k) {
      f.appendChild(h("a", { href: "#/schemes", "aria-current": k === cur ? "true" : false, text: st(k) + " (" + by[k].length + ")",
        on: { click: function (e) { e.preventDefault(); S.filter = k; schemes(); } } }));
    });
    nodes.push(f);
    if (cur === "unverified") nodes.push(h("p", { class: "muted", text: L("We could not check the rules of these against an official source, so we cannot say if you qualify.",
      "यांचे नियम अधिकृत स्रोताशी तपासता आले नाहीत, म्हणून तुम्ही पात्र आहात का ते सांगता येत नाही.", "इनके नियम किसी आधिकारिक स्रोत से जाँचे नहीं जा सके, इसलिए पात्रता नहीं बता सकते।") }));
    by[cur].forEach(function (s) {
      nodes.push(h("a", { class: "card " + s.status, href: "#/scheme/" + s.id },
        (s.rank === 1 && s.status === "eligible") ? h("span", { class: "badge", text: L("Start here", "येथून सुरुवात", "यहाँ से शुरू") }) : null,
        h("strong", { text: s.name }), h("span", { class: "ben", text: s.benefit }), h("span", { class: "chip", text: st(s.status) })));
    });
    if (data.conflicts.length && cur === "eligible") {
      nodes.push(h("h2", { text: L("You cannot get both", "दोन्ही मिळत नाहीत", "दोनों नहीं मिल सकतीं") }));
      data.conflicts.forEach(function (c) { nodes.push(h("p", {}, h("strong", { text: c.a }), " / ", h("strong", { text: c.b }), h("br"), c.reason)); });
    }
    nodes.push(h("p", { class: "small muted", text: L("Decided by fixed rules, not by AI. Scheme details are in English for now.", "निर्णय ठरलेल्या नियमांनुसार, AI कडून नाही. योजनांची माहिती सध्या इंग्रजीत आहे.", "निर्णय तय नियमों से होता है, AI से नहीं। योजनाओं की जानकारी अभी अंग्रेज़ी में है।") }));
    nodes.push(h("div", { class: "alt" }, h("p", { text: L("This demo does not read papers, fill forms or track applications. The full app does.", "हा डेमो कागदपत्रे वाचत नाही, फॉर्म भरत नाही आणि अर्ज ट्रॅक करत नाही. पूर्ण अ‍ॅप ते करते.", "यह डेमो दस्तावेज़ नहीं पढ़ता, फ़ॉर्म नहीं भरता और आवेदन ट्रैक नहीं करता। पूरा ऐप करता है।") }),
      h("a", { class: "btn quiet", href: "https://github.com/naman616/sahayak#run-it", rel: "noopener", text: L("Run the full app", "पूर्ण अ‍ॅप चालवा", "पूरा ऐप चलाएँ") }), note()));
    show(nodes);
  }

  function scheme(id) {
    var data = py("results", pj(), S.lang), s = data.schemes.filter(function (x) { return x.id === id; })[0];
    if (!s) return go("#/schemes");
    var n = [h("p", {}, h("a", { href: "#/schemes", text: L("Back to schemes", "योजनांकडे परत", "योजनाओं पर वापस") })), h("h1", { text: s.name }),
      h("p", {}, h("span", { class: "chip", text: st(s.status) }), " ", h("span", { class: "muted small", text: s.level }))];
    if (s.status === "eligible") n.push(h("p", { class: "alert ok", text: L("You may qualify for this scheme.", "तुम्ही या योजनेसाठी पात्र असू शकता.", "आप इस योजना के पात्र हो सकते हैं।") }));
    if (s.status === "unverified") n.push(h("p", { class: "alert warn", text: L("We could not check this scheme's rules against an official source, so we cannot say if you qualify. Ask at the office below.", "या योजनेचे नियम अधिकृत स्रोताशी तपासता आले नाहीत, म्हणून तुम्ही पात्र आहात का ते सांगता येत नाही. खालील कार्यालयात विचारा.", "इस योजना के नियम आधिकारिक स्रोत से जाँचे नहीं जा सके, इसलिए पात्रता नहीं बता सकते। नीचे दिए कार्यालय में पूछें।") }));
    if (s.status === "not_eligible") n.push(h("p", { class: "alert bad", text: L("You do not meet a rule of this scheme (marked below).", "तुम्ही या योजनेचा एक नियम पूर्ण करत नाही (खाली खूण केले आहे).", "आप इस योजना का एक नियम पूरा नहीं करते (नीचे चिह्नित)।") }));
    n.push(h("h2", { text: L("What you get", "काय मिळते", "क्या मिलता है") }), h("p", { text: s.benefit }), h("p", { text: s.summary }),
      h("h2", { text: L("Why", "कारण", "कारण") }), h("p", { text: s.reason }));
    var ul = h("ul", { class: "rules" });
    s.rules.forEach(function (r) {
      ul.appendChild(h("li", { class: r.result }, h("b", { "aria-hidden": "true", text: { pass: "✓", fail: "✗", unknown: "?" }[r.result] }),
        h("span", {}, h("span", { class: "small muted", text: { pass: L("Yes", "होय", "हाँ"), fail: L("No", "नाही", "नहीं"), unknown: L("Not known yet", "अजून माहीत नाही", "अभी पता नहीं") }[r.result] + ": " }),
          r.text, r.kind === "advisory" ? h("span", { class: "small muted", text: " (" + L("for your information", "माहितीसाठी", "जानकारी के लिए") + ")" }) : null)));
    });
    n.push(ul);
    if (s.status !== "not_eligible") {
      n.push(h("h2", { text: L("Where to go and what to do", "कुठे जायचे आणि काय करायचे", "कहाँ जाना है और क्या करना है") }), h("p", { class: "muted", text: s.apply_note }),
        h("p", { class: "small muted", text: L("Your place: ", "तुमचे ठिकाण: ", "आपका स्थान: ") + (data.where || L("not given. Use the 'Near me' links.", "दिलेले नाही. 'माझ्या जवळ' दुवे वापरा.", "दिया नहीं। 'मेरे पास' लिंक उपयोग करें।")) }));
      var ol = h("ol", { class: "steps" }); s.steps.forEach(function (x) { ol.appendChild(h("li", { text: x })); }); n.push(ol);
      s.offices.forEach(function (o) {
        n.push(h("div", { class: "office" }, h("strong", { text: o.name }), h("br"), h("span", { class: "muted", text: o.what }), h("br"),
          h("a", { class: "btn quiet", href: safeUrl(o.map), target: "_blank", rel: "noopener", text: L("Find on map", "नकाशावर पहा", "नक्शे पर देखें") }),
          h("a", { class: "btn quiet", href: safeUrl(o.near_me), target: "_blank", rel: "noopener", text: L("Near me", "माझ्या जवळ", "मेरे पास") })));
      });
      n.push(h("p", { class: "small muted", text: L("Map results are not official. Check the address and opening hours before you go. A map link opens Google Maps in a new tab.", "नकाशावरील निकाल अधिकृत नसतात. जाण्यापूर्वी पत्ता आणि वेळ तपासा. नकाशाचा दुवा Google Maps नव्या टॅबमध्ये उघडतो.", "नक्शे के नतीजे आधिकारिक नहीं होते। जाने से पहले पता और समय जाँचें। नक्शे की लिंक Google Maps नए टैब में खोलती है।") }));
    }
    var chk = h("ul", { class: "chk" }); s.papers.forEach(function (p) { chk.appendChild(h("li", { text: "☐ " + p })); });
    n.push(h("h2", { text: L("Papers to carry", "सोबत न्यायची कागदपत्रे", "साथ ले जाने के दस्तावेज़") }), chk,
      h("a", { class: "btn quiet", href: safeUrl(s.apply_url), target: "_blank", rel: "noopener", text: L("Official page", "अधिकृत पान", "आधिकारिक पृष्ठ") }),
      h("details", {}, h("summary", { text: L("How we checked this", "आम्ही हे कसे तपासले", "हमने यह कैसे जाँचा") }),
        h("p", {}, h("strong", { text: L("Last checked: ", "शेवटची तपासणी: ", "अंतिम जाँच: ") }), s.last_verified || L("not checked", "तपासलेले नाही", "जाँचा नहीं")),
        h("p", {}, h("strong", { text: L("Deadline: ", "शेवटची तारीख: ", "अंतिम तिथि: ") }), s.deadline), s.note ? h("p", { text: s.note }) : null, h("p", { class: "src", text: s.source_url })));
    show(n);
  }

  function answers() {
    var rows = py("answers", pj(), S.lang);
    var n = [h("h1", { text: L("My answers", "माझी उत्तरे", "मेरे जवाब") }),
      h("p", { text: L("Wrong answer? Change it. The schemes list updates.", "उत्तर चुकले का? बदला. योजनांची यादी बदलेल.", "जवाब गलत है? बदलें। योजनाओं की सूची बदल जाएगी।") })];
    rows.forEach(function (r) {
      n.push(h("div", { class: "office" }, h("p", { class: "small muted", style: "margin:0", text: r.q }), h("p", { style: "margin:.2rem 0" }, h("strong", { text: r.value })),
        h("button", { class: "btn quiet", text: L("Change", "बदला", "बदलें"), on: { click: function () {
          S.profile = py("reopen", pj(), r.field); S.force = r.field; go("#/ask"); } } })));
    });
    if (!rows.length) n.push(h("p", { text: L("No answers yet.", "अजून उत्तरे नाहीत.", "अभी कोई जवाब नहीं।") }));
    n.push(h("a", { class: "btn go", href: "#/ask", text: L("Back to questions", "प्रश्नांकडे परत", "सवालों पर वापस") }));
    show(n);
  }

  // ---------------------------------------------------------------- routing
  function route() {
    var parts = location.hash.replace(/^#\/?/, "").split("/");
    if (S.engine !== "ready") { chrome(); return intro(); }
    try {
      if (parts[0] === "schemes") schemes(); else if (parts[0] === "scheme") scheme(parts[1]);
      else if (parts[0] === "answers") answers(); else ask();
    } catch (e) { fail(e); }
  }
  window.addEventListener("hashchange", route);
  document.documentElement.lang = S.lang;
  route();
})();
