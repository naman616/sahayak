"""The GitHub Pages site is generated from the scheme data. It must match it, load nothing from other websites, and link safely."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import build_site  # noqa: E402

from sahayak import schemes  # noqa: E402


def test_docs_folder_is_up_to_date():
    """If this fails, run: python scripts/build_site.py"""
    for name, body in build_site.build_files().items():
        assert (ROOT / "docs" / name).read_bytes() == body, f"docs/{name} is out of date: run python scripts/build_site.py"


def test_every_scheme_is_on_the_site_and_the_numbers_are_true():
    html = (ROOT / "docs" / "index.html").read_text(encoding="utf8")
    all_s = schemes.all_active()
    assert html.count('<article class="scheme"') == len(all_s) == 44
    verified = sum(s["verified"] for s in all_s)
    assert f"<b>{len(all_s)}</b> schemes" in html and f"<b>{verified}</b> checked" in html
    assert len(re.findall(r'<article class="scheme"[^>]*data-verified="no"', html)) == len(all_s) - verified
    data = json.loads((ROOT / "docs" / "schemes.json").read_text(encoding="utf8"))
    assert {d["id"] for d in data} == {s["id"] for s in all_s}
    for d in data:
        assert d["required_rules"] and d["source_url"].startswith("http")


def test_the_site_is_self_contained_and_links_are_safe():
    html = (ROOT / "docs" / "index.html").read_text(encoding="utf8")
    assert not re.search(r'<script[^>]+src="https?:', html) and not re.search(r'<link[^>]+href="https?:', html)   # no outside code, fonts or styles
    assert not re.search(r'<img[^>]+src="https?:', html)
    hrefs = re.findall(r'href="([^"]*)"', html)
    assert hrefs and not [h for h in hrefs if h.lower().startswith(("javascript:", "data:", "vbscript:"))]
    for src in re.findall(r'src="(img/[^"]+)"', html):
        assert (ROOT / "docs" / src).exists(), src
    assert (ROOT / "docs" / ".nojekyll").exists()


def test_scheme_text_is_escaped_in_the_site(monkeypatch):
    s = dict(build_site.SCHEMES[0], name='<img src=x onerror=alert(1)> & Co', summary="<script>alert(1)</script>")
    monkeypatch.setattr(build_site, "SCHEMES", [s] + build_site.SCHEMES[1:])
    page = build_site.build()["index.html"]
    assert "<script>alert(1)</script>" not in page and "<img src=x onerror" not in page and "&lt;script&gt;" in page


def test_license_and_readme_basics():
    assert (ROOT / "LICENSE").read_text(encoding="utf8").startswith("MIT License")
    readme = (ROOT / "README.md").read_text(encoding="utf8")
    assert "naman616.github.io/sahayak" in readme and "MIT" in readme
    for section in ("Why this exists", "What it does", "How it works", "Run it", "Tests", "Limits"):
        assert section in readme
    for img in re.findall(r'src="(docs/img/[^"]+)"', readme):
        assert (ROOT / img).exists(), img


def test_the_demo_page_is_safe_by_construction():
    js = (ROOT / "scripts" / "demo" / "demo.js").read_text(encoding="utf8")
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "localStorage", "sessionStorage", "document.cookie"):
        assert bad not in js, bad                                    # text only, nothing stored
    assert "pyodide/v0.29.5/full/" in js and 'PYODIDE_SRI = "sha384-' in js          # pinned version, integrity hash
    page = (ROOT / "docs" / "demo" / "index.html").read_text(encoding="utf8")
    assert re.findall(r"<script[^>]*>", page) == ['<script src="demo.js" defer>', "<noscript>"][:1]
    assert not re.search(r"<script>[^<]", page)                      # no inline code
    z = __import__("zipfile").ZipFile(ROOT / "docs" / "demo" / "engine.zip")
    names = {i.filename for i in z.infolist()}
    assert "sahayak/demo.py" in names and not any(n in names for n in ("sahayak/db.py", "sahayak/tools.py", "sahayak/forms.py", "sahayak/agent.py"))
    assert (ROOT / "docs" / "demo" / "app.css").read_bytes() == (ROOT / "web" / "static" / "app.css").read_bytes().replace(b"\r\n", b"\n")


def test_the_landing_page_links_to_the_demo():
    html = (ROOT / "docs" / "index.html").read_text(encoding="utf8")
    assert html.count('href="demo/"') >= 2 and "Try the questions" in html
