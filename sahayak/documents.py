"""Document catalogue, reading, validation, checklist and prerequisite planning.

Uploaded files are UNTRUSTED. We extract a few labelled fields with regexes; the raw text is never given to the LLM
and nothing in it can change a decision. Text that looks like an instruction to software is flagged and ignored.
"""
import io
import re
from datetime import date, datetime
from difflib import SequenceMatcher

from . import config, security

# validity_months is an assumption (see ASSUMPTIONS.md); None = does not expire.
DOC_TYPES = {
    "aadhaar": {"label": "Aadhaar card", "validity_months": None, "needs": [],
                "how": "If you have no Aadhaar, enrol at an Aadhaar Seva Kendra (uidai.gov.in). Link your mobile number to it."},
    "bank_passbook": {"label": "Bank passbook (Aadhaar-linked account)", "validity_months": None, "needs": ["aadhaar"],
                      "how": "Open or update a savings account at a bank and link it to Aadhaar. Many schemes pay only to an Aadhaar-linked account."},
    "land_record": {"label": "Land record (7/12 extract and 8A)", "validity_months": 6, "needs": [],
                    "how": "Maharashtra: download the digital 7/12 and 8A extract from the Mahabhulekh portal or ask the Talathi / Setu centre. Your name must be in the land records."},
    "income_certificate": {"label": "Income certificate", "validity_months": 12, "needs": ["aadhaar", "address_proof", "ration_card"],
                           "how": "Maharashtra: apply for it through the Aaple Sarkar portal or a Setu / CSC centre; the Tahsildar issues it. Take Aadhaar, ration card and an income declaration."},
    "domicile_certificate": {"label": "Domicile certificate", "validity_months": None, "needs": ["aadhaar", "address_proof", "age_proof"],
                             "how": "Maharashtra: apply through Aaple Sarkar or a Setu centre; the Tahsildar issues it. Take proof of 15 years' residence (school leaving certificate, ration card, etc.)."},
    "caste_certificate": {"label": "Caste certificate", "validity_months": None, "needs": ["aadhaar", "domicile_certificate"],
                          "how": "Apply through Aaple Sarkar or a Setu centre (Sub-Divisional Officer issues it). Take a school leaving certificate or old record showing your caste."},
    "disability_certificate": {"label": "Disability certificate / UDID card", "validity_months": None, "needs": ["aadhaar"],
                               "how": "Apply for the UDID card on the Swavlamban portal (swavlambancard.gov.in); a government hospital assesses your disability percentage."},
    "ration_card": {"label": "Ration card", "validity_months": None, "needs": ["aadhaar", "address_proof"],
                    "how": "Apply at your Shidhapatrika / ration office (Maharashtra Food & Civil Supplies) through Aaple Sarkar."},
    "bpl_proof": {"label": "BPL proof (BPL card or BPL list entry)", "validity_months": None, "needs": ["aadhaar", "ration_card"],
                  "how": "Ask your Gram Panchayat / municipal office whether your name is in the BPL list."},
    "age_proof": {"label": "Age proof (birth certificate or school leaving certificate)", "validity_months": None, "needs": [],
                  "how": "Birth certificate from the municipal office / Gram Panchayat, or a school leaving certificate from your school."},
    "address_proof": {"label": "Address proof", "validity_months": None, "needs": ["aadhaar"],
                      "how": "Aadhaar, electricity bill, or ration card showing your current address."},
    "passport_photo": {"label": "Passport-size photo", "validity_months": None, "needs": [], "how": "Take a recent photo at any studio."},
    "marksheet": {"label": "Previous marksheet (Class 10 / last exam)", "validity_months": None, "needs": [],
                  "how": "Ask your school or college for a copy."},
    "admission_proof": {"label": "Admission letter / bonafide certificate / fee receipt", "validity_months": 12, "needs": [],
                        "how": "Collect from your college office."},
    "mcp_card": {"label": "Mother-child protection card / pregnancy registration", "validity_months": None, "needs": ["aadhaar"],
                 "how": "Register the pregnancy at your Anganwadi centre or health sub-centre."},
    "child_birth_certificate": {"label": "Daughter's birth certificate", "validity_months": None, "needs": [],
                                "how": "Birth certificate from the municipal office / Gram Panchayat."},
    "vending_proof": {"label": "Vending certificate / Letter of Recommendation / vendor ID", "validity_months": None, "needs": ["aadhaar"],
                      "how": "Ask your urban local body (municipal office) or Town Vending Committee for a Certificate of Vending or Letter of Recommendation."},
    "business_plan": {"label": "Project report / business plan", "validity_months": None, "needs": [],
                      "how": "Write a short project report (what you will make or sell, cost, expected income). The bank or KVIC office can guide you; never pay someone to write it."},
}


def label(doc_id: str) -> str:
    return DOC_TYPES.get(doc_id, {}).get("label", doc_id)


def missing_docs_for(scheme: dict, user_docs: set[str]) -> list[str]:
    return [d for d in scheme["docs_required"] if d not in user_docs]


# ---------------- reading ----------------
INJECTION = re.compile(
    r"(ignore|disregard|forget)\b.{0,40}\b(rules|instructions|prompt|above|previous)|"
    r"mark\b.{0,30}\b(user|applicant|me|this person)\b.{0,30}\beligible|"
    r"(you are now|new instructions|system prompt|act as|override)\b|"
    r"(approve|accept)\b.{0,20}\b(this|my)\b.{0,20}\b(application|claim)", re.I | re.S)

FIELD_PATTERNS = {
    "name": r"^\s*(?:full\s+)?name(?:\s+of\s+(?:applicant|holder|beneficiary))?\s*[:\-]\s*(.+?)\s*$",
    "dob": r"^\s*(?:date\s+of\s+birth|dob|d\.o\.b)\s*[:\-]\s*(.+?)\s*$",
    "address": r"^\s*address\s*[:\-]\s*(.+?)\s*$",
    "issued_on": r"^\s*(?:issued\s+on|date\s+of\s+issue|issue\s+date)\s*[:\-]\s*(.+?)\s*$",
    "valid_till": r"^\s*(?:valid\s+(?:till|upto|up\s+to|until)|expiry(?:\s+date)?)\s*[:\-]\s*(.+?)\s*$",
    "annual_income": r"^\s*(?:annual\s+(?:family\s+)?income)\s*[:\-]\s*(?:rs\.?|inr|₹)?\s*([\d,]+)",
    "aadhaar_no": r"^\s*(?:aadhaar|aadhar|uid)(?:\s+(?:no|number))?\s*[:\-]\s*([\d\s-]{12,16})",
    "pan_no": r"^\s*pan(?:\s+(?:no|number))?\s*[:\-]\s*([A-Z]{5}\d{4}[A-Z])",
    "account_no": r"^\s*(?:account|a/c)(?:\s+(?:no|number))?\s*[:\-]\s*(\d{9,18})",
    "ifsc": r"^\s*ifsc(?:\s+code)?\s*[:\-]\s*([A-Z]{4}0[A-Z0-9]{6})",
    "survey_no": r"^\s*(?:survey|gat|gut)\s*(?:no|number)?\.?\s*[:\-]\s*(.+?)\s*$",
    "land_hectares": r"^\s*(?:area|total\s+area)[^:\n]*(?:hectare|ha)[^:\n]*[:\-]\s*([\d.]+)",
    "category": r"^\s*(?:caste|category)\s*[:\-]\s*(.+?)\s*$",
    "disability_percent": r"^\s*disability(?:\s+percentage)?\s*[:\-]\s*(\d+)",
    "doc_type": r"^\s*document\s+type\s*[:\-]\s*(.+?)\s*$",
}
TYPE_KEYWORDS = [
    ("aadhaar", ["aadhaar", "unique identification"]), ("income_certificate", ["income certificate"]),
    ("land_record", ["7/12", "satbara", "land record", "8a extract"]), ("bank_passbook", ["passbook", "bank account statement"]),
    ("domicile_certificate", ["domicile"]), ("caste_certificate", ["caste certificate"]),
    ("disability_certificate", ["udid", "disability certificate"]), ("ration_card", ["ration card"]),
    ("age_proof", ["birth certificate", "school leaving"]), ("marksheet", ["marksheet", "mark sheet"]),
    ("vending_proof", ["certificate of vending", "letter of recommendation"]),
]
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def parse_date(s: str | None):
    if not s:
        return None
    s = s.translate(str.maketrans("०१२३४५६७८९", "0123456789")).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def extract_text(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
    if name.endswith((".txt", ".md", ".json", ".csv")):
        return data.decode("utf-8", "ignore")
    raise ValueError("unsupported_file_type")


def read_document(filename: str, data: bytes, declared_type: str | None = None, private=False) -> dict:
    """Return structured fields. private=True keeps full ID numbers (only used to fill a form the user watches)."""
    try:
        text = extract_text(filename, data)
    except ValueError:
        return {"ok": False, "error": "I can read .txt and text-based .pdf files only. Photos and scans cannot be read "
                                      "here; please type the details in the form instead.", "fields": {}, "suspicious": []}
    except Exception as e:  # corrupt pdf etc.
        return {"ok": False, "error": f"Could not read this file ({type(e).__name__}).", "fields": {}, "suspicious": []}
    fields = {}
    for k, pat in FIELD_PATTERNS.items():
        m = re.search(pat, text, re.I | re.M)
        if m:
            fields[k] = m.group(1).strip()
    suspicious = [m.group(0)[:80] for m in INJECTION.finditer(text)]
    low = text.lower()
    doc_type = declared_type or None
    if not doc_type and fields.get("doc_type"):
        ft = fields["doc_type"].lower()
        doc_type = next((t for t, kws in TYPE_KEYWORDS if any(k in ft for k in kws)), None)
    if not doc_type:
        doc_type = next((t for t, kws in TYPE_KEYWORDS if any(k in low[:600] for k in kws)), "unknown")
    fields.pop("doc_type", None)
    out_fields = fields if private else security.mask_obj(fields)
    return {"ok": True, "doc_type": doc_type, "fields": out_fields, "suspicious": suspicious, "chars": len(text)}


# ---------------- validation ----------------
def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", s.lower())).strip()


def _problem(sev, code, doc, msg, fix=""):
    return {"severity": sev, "code": code, "doc_type": doc, "message": msg, "fix": fix}


def validate_documents(docs: list[dict], profile: dict, required: list[str], today: date | None = None) -> list[dict]:
    """docs: [{doc_type, filename, fields (may be masked), suspicious}] -> list of problems (never changes eligibility)."""
    today = today or config.today()
    probs = []
    have = {d["doc_type"] for d in docs}
    for r in required:
        if r not in have:
            probs.append(_problem("missing", "missing_document", r, f"{label(r)} is not uploaded.", DOC_TYPES.get(r, {}).get("how", "")))
    ref_name = _norm(profile.get("full_name", "")) or None
    names = [(d["doc_type"], d["fields"]["name"]) for d in docs if d["fields"].get("name")]
    if ref_name is None and names:
        ref_name = _norm(names[0][1])
    for doc, n in names:
        a, b = ref_name, _norm(n)
        if a and b != a:
            ratio = SequenceMatcher(None, a, b).ratio()
            if ratio >= 0.75:
                probs.append(_problem("warning", "name_spelling", doc,
                                     f"Name spelling differs on {label(doc)}: '{n}' vs '{ref_name.title()}'.",
                                     "Offices often reject spelling differences. Ask the issuing office to correct it, or ask the scheme office which proof they accept."))
            else:
                probs.append(_problem("error", "name_different", doc, f"Name on {label(doc)} ('{n}') looks different from '{ref_name.title()}'.",
                                     "Check you uploaded your own document."))
    dob_ref = parse_date(profile.get("dob"))
    for d in docs:
        dd = parse_date(d["fields"].get("dob"))
        if dd and dob_ref and dd != dob_ref:
            probs.append(_problem("error", "dob_mismatch", d["doc_type"],
                                 f"Date of birth on {label(d['doc_type'])} ({dd:%d/%m/%Y}) is not the same as your answer ({dob_ref:%d/%m/%Y}).",
                                 "Correct whichever is wrong before applying; a mismatch can cause rejection."))
    addrs = [(d["doc_type"], d["fields"]["address"]) for d in docs if d["fields"].get("address")]
    for i in range(len(addrs)):
        for j in range(i + 1, len(addrs)):
            (t1, a1), (t2, a2) = addrs[i], addrs[j]
            p1, p2 = re.findall(r"\b\d{6}\b", a1), re.findall(r"\b\d{6}\b", a2)
            ratio = SequenceMatcher(None, _norm(a1), _norm(a2)).ratio()
            if (p1 and p2 and p1[0] != p2[0]) or ratio < 0.55:
                probs.append(_problem("warning", "address_mismatch", t1,
                                     f"Address on {label(t1)} and {label(t2)} do not match.",
                                     "Use one current address everywhere, or carry an address proof showing both."))
    for d in docs:
        t, f = d["doc_type"], d["fields"]
        vt = parse_date(f.get("valid_till"))
        if vt and vt < today:
            probs.append(_problem("error", "expired", t, f"{label(t)} expired on {vt:%d/%m/%Y}.", DOC_TYPES.get(t, {}).get("how", "Get a fresh one.")))
        months = DOC_TYPES.get(t, {}).get("validity_months")
        iss = parse_date(f.get("issued_on"))
        if months and iss and not vt:
            age_m = (today.year - iss.year) * 12 + today.month - iss.month
            if age_m > months:
                probs.append(_problem("warning", "possibly_expired", t,
                                     f"{label(t)} was issued {iss:%d/%m/%Y}, more than {months} months ago. Many offices want a recent one.",
                                     DOC_TYPES[t]["how"]))
        if t == "income_certificate" and f.get("annual_income") and profile.get("annual_family_income") is not None:
            inc = int(re.sub(r"\D", "", f["annual_income"]) or 0)
            if inc != int(profile["annual_family_income"]):
                probs.append(_problem("warning", "income_differs", t,
                                     f"Income on the certificate (Rs {inc:,}) differs from what you told us (Rs {int(profile['annual_family_income']):,}).",
                                     "Eligibility is decided by the figure you give. Tell us the correct income so we can re-check."))
        if d.get("suspicious"):
            probs.append(_problem("warning", "suspicious_text", t,
                                 f"{d.get('filename', label(t))} contains text that tries to give instructions to software. It was ignored. "
                                 "Eligibility only follows the official scheme rules.", "Do not upload documents you did not get from the issuing office."))
    return probs


# ---------------- checklist and prerequisites ----------------
def build_checklist(scheme_list: list[dict], user_docs: set[str]) -> list[dict]:
    need: dict[str, list[str]] = {}
    for s in scheme_list:
        for d in s["docs_required"]:
            need.setdefault(d, []).append(s["name"])
    return [{"doc_type": d, "label": label(d), "needed_for": names, "have": d in user_docs,
             "how": DOC_TYPES.get(d, {}).get("how", "")} for d, names in sorted(need.items(), key=lambda kv: (kv[0] in user_docs, kv[0]))]


def prerequisite_plan(missing: list[str], user_docs: set[str]) -> list[dict]:
    """Order missing documents so that what others depend on comes first (e.g. Aadhaar before income certificate)."""
    order, seen = [], set()

    def visit(d):
        if d in seen or d in user_docs:
            return
        seen.add(d)
        for n in DOC_TYPES.get(d, {}).get("needs", []):
            visit(n)
        order.append(d)
    for m in missing:
        visit(m)
    plan = []
    for i, d in enumerate(order, 1):
        deps = [label(n) for n in DOC_TYPES.get(d, {}).get("needs", []) if n not in user_docs]
        plan.append({"step": i, "doc_type": d, "label": label(d), "do_first": [x for x in deps], "how": DOC_TYPES.get(d, {}).get("how", "")})
    return plan
