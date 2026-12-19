"""The in-browser demo runs the app's real Python engine through Pyodide. It must give exactly the same answers as the app.

Needs a network connection (Pyodide is downloaded from its CDN) and Playwright's Chromium; skipped when either is missing.
"""
import functools
import http.server
import threading
import urllib.request
from pathlib import Path

import pytest

from sahayak import interview, matcher

ROOT = Path(__file__).resolve().parent.parent
PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.js"

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def _online():
    try:
        urllib.request.urlopen(PYODIDE, timeout=6).read(10)
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(sync_playwright is None or not _online(), reason="needs Playwright and a network connection")

ANS = {"state": "Maharashtra", "dob": "12/06/1990", "gender": "male", "occupation": "farmer", "residence": "rural", "has_bank_account": "yes",
       "owns_agri_land": "yes", "land_hectares": "3 acre", "disability_percent": "0", "house_status": "kutcha", "received_housing_assistance": "no",
       "category": "general", "annual_family_income": "90000", "district": "Pune", "taluka": "Haveli"}


@pytest.fixture(scope="module")
def site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT / "docs"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _python_answer(field, label_value=None):
    return ANS.get(field, "no")


def _expected(answers):
    """The app's own engine, answering the same way."""
    p, order = {}, []
    for _ in range(80):
        f = interview.next_field(p, set())
        if f is None:
            break
        order.append(f)
        p = interview.apply_answer(p, f, answers.get(f, "no"))
    res = matcher.match_all(p, set())
    return order, [r["scheme_id"] for r in res if r["status"] == "eligible"], len([r for r in res if r["status"] == "unverified"])


CODE = {"English": "en", "मराठी": "mr", "हिन्दी": "hi"}
YESNO = {"en": ("Yes", "No"), "mr": ("होय", "नाही"), "hi": ("हाँ", "नहीं")}
STATE = {"en": "Maharashtra", "mr": "महाराष्ट्र", "hi": "महाराष्ट्र"}


def _drive(page, base, lang="English"):
    code = CODE[lang]
    page.set_default_timeout(180000)   # the first visit downloads Pyodide; a slow connection must not fail the test
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base + "/demo/")
    page.get_by_role("button", name=lang).click()
    page.locator("main button.big.go").first.click()          # Start the questions
    asked = []
    for _ in range(80):
        page.wait_for_selector("#q, .card, .filters", timeout=90000)
        if not page.locator("#q").count():
            break
        field = page.locator("#q").get_attribute("data-field")
        asked.append(field)
        spec = interview.FIELDS[field]
        want = ANS.get(field, "no")
        if field == "state":
            page.get_by_role("button", name=STATE[code], exact=True).click()
        elif spec["type"] == "bool":
            page.get_by_role("button", name=YESNO[code][0 if interview.parse_answer(field, want) else 1], exact=True).click()
        elif spec["type"] == "choice":
            page.get_by_role("button", name=interview.choice_label(interview.parse_answer(field, want), code), exact=True).click()
        elif page.locator("select#t").count():
            page.select_option("select#t", want)
            page.locator("main form button").click()
        else:
            page.fill("input#t", want)
            page.locator("main form button").first.click()
        page.wait_for_timeout(60)
    return asked, errors


def test_the_demo_asks_the_same_questions_and_finds_the_same_schemes_as_the_app(site):
    order, expected, unverified = _expected(ANS)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        asked, errors = _drive(page, site)
        page.wait_for_selector(".card")
        got = [h.split("/")[-1] for h in page.eval_on_selector_all("a.card.eligible", "els => els.map(e => e.getAttribute('href'))")]
        assert not errors, errors
        assert asked == order                                   # the same 20 questions in the same order
        assert got == expected and len(got) == 13               # the same schemes, best first
        assert page.locator(".filters a", has_text="Not checked yet").inner_text().endswith(f"({unverified})")
        # a scheme page: where to go with map links, papers, how it was checked
        page.locator("a.card.eligible").first.click()
        page.wait_for_selector("h1")
        body = page.inner_text("main")
        assert "Where to go" in body and "Papers to carry" in body and "Haveli" in page.inner_text(".src, main")
        maps = page.eval_on_selector_all("a[href*='google.com/maps']", "els => els.map(e => e.href)")
        assert maps and all("Haveli" in m and "Pune" in m for m in maps[::2])
        b.close()


def test_the_demo_is_private_and_safe(site):
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        calls = []
        page.on("request", lambda r: calls.append(r.url))
        _drive(page, site)
        page.wait_for_selector(".card")
        hosts = {u.split("/")[2] for u in calls}
        assert hosts <= {site.split("//")[1], "cdn.jsdelivr.net"}, hosts      # only this site and the pinned Pyodide download
        assert not [u for u in calls if "cdn.jsdelivr.net" in u and "/pyodide/v0.29.5/full/" not in u]
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0 and not page.context.cookies()   # nothing stored
        # nothing from the engine becomes HTML
        assert page.evaluate("document.querySelectorAll('main script, main img, main iframe').length") == 0
        b.close()


def test_changing_an_answer_and_other_languages(site):
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        _drive(page, site, "मराठी")
        page.wait_for_selector(".card")
        assert page.locator("h1").inner_text() == "तुमच्यासाठी योजना"
        page.get_by_role("link", name="माझी उत्तरे").click()
        page.get_by_role("button", name="बदला").first.click()           # change the state answer
        page.wait_for_selector("#q")
        assert page.locator("#q").get_attribute("data-field") == "state"
        page.get_by_role("button", name="महाराष्ट्र").click()
        page.wait_for_selector(".card")                                 # a changed answer returns to the schemes
        page.get_by_role("button", name="हिन्दी").click()
        assert page.locator("h1").inner_text() == "आपके लिए योजनाएँ"
        b.close()


def test_the_pinned_pyodide_matches_its_integrity_hash():
    import base64
    import hashlib
    js = (ROOT / "scripts" / "demo" / "demo.js").read_text(encoding="utf8")
    pinned = __import__("re").search(r'PYODIDE_SRI = "sha384-([^"]+)"', js).group(1)
    body = urllib.request.urlopen(PYODIDE, timeout=15).read()
    assert base64.b64encode(hashlib.sha384(body).digest()).decode() == pinned
