"""Playwright runner: fills a form, then hands over to the human. Run as `python -m sahayak.form_runner` (job JSON on stdin).

What the human does (never this code): log in, enter the OTP, solve the captcha, press the final submit.
Guards below refuse to type into password/OTP/captcha inputs or to click anything that submits.
"""
import json
import re
import sys
import time
from urllib.parse import urlparse

DENY_ATTR = re.compile(r"pass|otp|captcha|pin\b|cvv|security", re.I)
DENY_CLICK = re.compile(r"submit|confirm|pay|login|sign\s*in|verify|otp|captcha", re.I)
LOGIN_WAIT_S = 900
REVIEW_WAIT_S = 1800


class GuardError(Exception):
    pass


def check_fill_allowed(attrs: dict) -> None:
    """attrs: type/name/id/autocomplete/placeholder/aria-label of the element."""
    if (attrs.get("type") or "").lower() in ("password", "hidden", "file"):
        raise GuardError(f"refusing to fill input type={attrs.get('type')}")
    blob = " ".join(str(attrs.get(k) or "") for k in ("name", "id", "autocomplete", "placeholder", "aria-label", "class"))
    if DENY_ATTR.search(blob):
        raise GuardError(f"refusing to fill sensitive field: {blob.strip()[:60]}")


def check_click_allowed(attrs: dict) -> None:
    """The only click we ever make is the 'start application' navigation link."""
    if attrs.get("data-start-application") is None:
        raise GuardError("refusing to click: only the start-application link is allowed")
    blob = " ".join(str(attrs.get(k) or "") for k in ("type", "name", "id", "text", "data-final-submit"))
    if attrs.get("data-final-submit") is not None or DENY_CLICK.search(blob):
        raise GuardError("refusing to click a submit/login control")


def _attrs(el) -> dict:
    return el.evaluate("e => Object.fromEntries([...e.attributes].map(a => [a.name, a.value])"
                       ".concat([['text', (e.innerText||'').slice(0,60)]]))")


def safe_fill(page, key: str, value: str) -> str:
    el = page.query_selector(f'[name="{key}"]')
    if el is None:
        return "no_such_field"
    a = _attrs(el)
    check_fill_allowed(a)
    tag = el.evaluate("e => e.tagName.toLowerCase()")
    if tag == "select":
        try:
            el.select_option(value=value)
        except Exception:
            el.select_option(label=value)
    else:
        el.fill(str(value))
    return "filled"


def safe_click_start(page) -> bool:
    el = page.query_selector("a[data-start-application]")
    if el is None:
        return False
    check_click_allowed(_attrs(el))
    el.click()
    return True


def _write(path: str, **d):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f)


def run(job: dict) -> dict:
    from playwright.sync_api import sync_playwright
    sf = job["status_file"]
    base = job["portal_url"].rstrip("/")
    report = {"filled": [], "skipped": [], "refused": []}
    with sync_playwright() as p:
        args = [f"--remote-debugging-port={job['cdp_port']}"] if job.get("cdp_port") else []  # lets a test play the human
        b = p.chromium.launch(headless=not job.get("headed", True), slow_mo=250 if job.get("headed", True) else 0, args=args)
        page = b.new_page(viewport={"width": 1100, "height": 900})
        page.goto(base + "/login?scheme=" + job["scheme_id"])
        _write(sf, state="waiting_for_login", message="Log in on the portal yourself: user id, password, OTP and captcha are for you to enter.", **report)
        deadline = time.time() + LOGIN_WAIT_S
        target = f"/apply/{job['scheme_id']}"
        while time.time() < deadline:
            path = urlparse(page.url).path
            if path == target:
                break
            if path == "/dashboard":
                safe_click_start(page)
            page.wait_for_timeout(500)
        else:
            _write(sf, state="timeout", message="Login was not completed in time.", **report)
            b.close()
            return report
        page.wait_for_selector("form#application")
        for key, val in job["values"].items():
            try:
                (report["filled"] if safe_fill(page, key, val) == "filled" else report["skipped"]).append(key)
            except GuardError as e:
                report["refused"].append({"field": key, "why": str(e)})
        _write(sf, state="awaiting_review_and_submit",
               message="Form filled. Check every field and press the final Submit button yourself.", **report)
        deadline = time.time() + REVIEW_WAIT_S
        while time.time() < deadline:
            if urlparse(page.url).path == "/confirmation":
                ref = page.inner_text("#reference-number").strip()
                _record_submission(job["app_id"], ref)
                _write(sf, state="submitted", reference=ref, message="You submitted the application.", **report)
                page.wait_for_timeout(2500)
                b.close()
                return dict(report, reference=ref)
            page.wait_for_timeout(500)
        _write(sf, state="timeout", message="Form was left unsubmitted.", **report)
        b.close()
    return report


def _record_submission(app_id: int, ref: str) -> None:
    from . import tracker
    tracker.mark_submitted(app_id, ref)


if __name__ == "__main__":
    run(json.loads(sys.stdin.read()))
