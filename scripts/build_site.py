"""Build the GitHub Pages site (docs/) from the same scheme data the app uses.

    python scripts/build_site.py          # writes docs/index.html, docs/schemes.json, docs/favicon.svg, docs/.nojekyll
    python scripts/build_site.py --check  # exit 1 if docs/ is out of date (a test runs this)

Only static files come out, which is all GitHub Pages serves. The app itself needs Python and runs on your own computer.
"""
import html
import io
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sahayak.documents import DOC_TYPES  # noqa: E402
from sahayak.schemes_seed import SCHEMES  # noqa: E402

GROUPS = {"farmers": "Farmers", "students": "Students", "women": "Women and girls", "senior": "Senior citizens",
          "disability": "People with disability", "health": "Health and insurance", "housing": "Housing", "business": "Small business"}
FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#17684a"/>'
           '<path d="M9 17l5 5 10-12" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/></svg>')
e = html.escape


def safe_url(u: str) -> str:
    return u if re.match(r"https?://[^\s<>\"']+$", u or "") else "#"


def card(s: dict) -> str:
    required = [r["text"] for r in s["rules"] if r["kind"] == "required"]
    papers = [DOC_TYPES.get(d, {}).get("label", d) for d in s["docs_required"]]
    text = " ".join([s["name"], s["summary"], s["benefit"]["text"], GROUPS[s["group"]], s["level"], s["ministry"]]).lower()
    badge = ('<li class="v">Checked ' + e(s["last_verified"]) + "</li>") if s["verified"] else '<li class="u">Not checked yet</li>'
    note = f'<p class="note">{e(s["verification_note"])}</p>' if s["verification_note"] else ""
    mode = "Online" if s["apply"]["mode"] == "online" else "At an office"
    extra = "".join(f'<br><a href="{e(safe_url(u))}" rel="noopener">{e(u)}</a>' for u in s.get("extra_sources", []))
    return f'''    <article class="scheme" data-group="{e(s["group"])}" data-level="{e(s["level"])}" data-verified="{"yes" if s["verified"] else "no"}" data-text="{e(text)}">
      <ul class="tags"><li>{e("Central" if s["level"] == "central" else s["level"])}</li><li>{e(GROUPS[s["group"]])}</li><li>{e(mode)}</li>{badge}</ul>
      <h3>{e(s["name"])}</h3>
      <p>{e(s["summary"])}</p>
      <p class="benefit"><strong>You get:</strong> {e(s["benefit"]["text"])}</p>
      <details><summary>Who qualifies, papers, how to apply</summary>
        <h4 style="margin:.4rem 0 .1rem;font-size:.95rem">Rules used</h4>
        <ul class="small">{"".join(f"<li>{e(t)}</li>" for t in required)}</ul>
        <h4 style="margin:.4rem 0 .1rem;font-size:.95rem">Papers</h4>
        <p class="small" style="font-size:.92rem">{e(", ".join(papers))}</p>
        <h4 style="margin:.4rem 0 .1rem;font-size:.95rem">How to apply</h4>
        <p style="font-size:.92rem">{e(s["apply"]["note"])}</p>
        <p style="font-size:.92rem"><strong>Deadline:</strong> {e(s["deadline"]["text"])}</p>
        {note}
        <p class="links"><a href="{e(safe_url(s["apply"]["url"]))}" rel="noopener">Official page</a><br>Source: <a href="{e(safe_url(s["source_url"]))}" rel="noopener">{e(s["source_url"])}</a>{extra}</p>
      </details>
    </article>'''


def build() -> dict[str, str]:
    S = sorted(SCHEMES, key=lambda s: (s["group"], s["name"]))
    verified = sum(s["verified"] for s in S)
    checked = max(s["last_verified"] for s in S if s["verified"])
    tpl = (ROOT / "scripts" / "site_template.html").read_text(encoding="utf8")
    page = (tpl.replace("{{TOTAL}}", str(len(S))).replace("{{VERIFIED}}", str(verified)).replace("{{UNVERIFIED}}", str(len(S) - verified))
               .replace("{{CENTRAL}}", str(sum(s["level"] == "central" for s in S))).replace("{{STATE}}", str(sum(s["level"] == "Maharashtra" for s in S)))
               .replace("{{CHECKED}}", e(checked)).replace("{{CARDS}}", "\n".join(card(s) for s in S))
               .replace("{{GROUP_OPTIONS}}", "".join(f'<option value="{k}">{e(v)}</option>' for k, v in GROUPS.items())))
    data = [{"id": s["id"], "name": s["name"], "level": s["level"], "group": s["group"], "ministry": s["ministry"], "summary": s["summary"],
             "benefit": s["benefit"]["text"], "verified": s["verified"], "last_verified": s["last_verified"], "source_url": s["source_url"],
             "apply_url": s["apply"]["url"], "apply_mode": s["apply"]["mode"], "apply_note": s["apply"]["note"], "deadline": s["deadline"]["text"],
             "papers": [DOC_TYPES.get(d, {}).get("label", d) for d in s["docs_required"]],
             "required_rules": [r["text"] for r in s["rules"] if r["kind"] == "required"], "note": s["verification_note"]} for s in S]
    return {"index.html": page, "schemes.json": json.dumps(data, ensure_ascii=False, indent=1) + "\n", "favicon.svg": FAVICON + "\n", ".nojekyll": ""}


# The files of the engine that the in-browser demo runs (no database, encryption, web or browser-automation code)
ENGINE_FILES = ["config", "rules", "matcher", "interview", "places", "documents", "security", "schemes", "schemes_seed",
                "schemes_seed2", "demo"]


def engine_zip() -> bytes:
    """A reproducible zip (fixed dates, fixed order) so `--check` can tell if it is out of date."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in ENGINE_FILES:
            info = zipfile.ZipInfo(f"sahayak/{name}.py", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, (ROOT / "sahayak" / f"{name}.py").read_bytes().replace(b"\r\n", b"\n"))
    return buf.getvalue()


def build_files() -> dict[str, bytes]:
    """Everything in docs/, as bytes."""
    files = {n: b.encode("utf8") for n, b in build().items()}
    for name in ("index.html", "demo.js", "demo.css"):
        files[f"demo/{name}"] = (ROOT / "scripts" / "demo" / name).read_bytes().replace(b"\r\n", b"\n")
    files["demo/app.css"] = (ROOT / "web" / "static" / "app.css").read_bytes().replace(b"\r\n", b"\n")   # the demo looks like the app
    files["demo/engine.zip"] = engine_zip()
    return files


def main() -> int:
    out = build_files()
    docs = ROOT / "docs"
    if "--check" in sys.argv:
        stale = [n for n, body in out.items() if not (docs / n).exists() or (docs / n).read_bytes() != body]
        print("docs/ is up to date" if not stale else f"docs/ is out of date: {stale}. Run python scripts/build_site.py")
        return 1 if stale else 0
    for name, body in out.items():
        path = docs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    print(f"wrote {len(out)} files to {docs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
