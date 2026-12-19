"""Privacy layer: masking, encrypted document vault, consent, delete-all (DPDP Act 2023 minded).

Rules: Aadhaar, PAN and bank numbers are masked in the UI, in the audit log and in anything sent to an LLM.
Full numbers exist only inside the encrypted vault and, at form-fill time, in the browser the user watches.
"""
import re
import shutil

import os

from . import config


def _aesgcm():
    """Loaded when a paper is stored or read, so reading answers (and the in-browser demo) never needs the encryption library."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM


class _LazyDb:
    def __getattr__(self, name):
        from . import db as real
        return getattr(real, name)


db = _LazyDb()   # the database module is only loaded when something is actually read or written

CONSENT_VERSION = "v1"
CONSENT_TEXT = {
    "en": "I agree that this app may store the details I enter and the documents I upload, encrypted on this computer, "
          "only to find schemes and prepare my applications. I can delete everything at any time.",
    "hi": "मैं सहमत हूँ कि यह ऐप मेरी दी गई जानकारी और अपलोड किए दस्तावेज़ इसी कंप्यूटर पर एन्क्रिप्ट करके केवल योजनाएँ खोजने और आवेदन तैयार करने के लिए रखे। मैं कभी भी सब कुछ मिटा सकता/सकती हूँ।",
    "mr": "मी सहमत आहे की हे अ‍ॅप मी दिलेली माहिती आणि अपलोड केलेली कागदपत्रे याच संगणकावर एन्क्रिप्ट करून फक्त योजना शोधण्यासाठी आणि अर्ज तयार करण्यासाठी ठेवेल. मी कधीही सर्व काही हटवू शकतो/शकते.",
}

_DEV = str.maketrans("०१२३४५६७८९", "0123456789")
AADHAAR = re.compile(r"(?<![\dA-Za-z])(\d{4})[ -]?(\d{4})[ -]?(\d{4})(?![\dA-Za-z])")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
ACCOUNT = re.compile(r"(?<!\d)\d{9,18}(?!\d)")
SENSITIVE_KEYS = ("aadhaar", "aadhar", "pan_no", "pan_number", "account", "bank_acct")


def mask_pii(text: str) -> str:
    if not isinstance(text, str):
        return text
    t = text.translate(_DEV)
    t = AADHAAR.sub(lambda m: "XXXX XXXX " + m.group(3), t)
    t = PAN.sub(lambda m: "XXXXXX" + m.group(0)[-4:], t)
    t = ACCOUNT.sub(lambda m: "X" * (len(m.group(0)) - 4) + m.group(0)[-4:], t)
    return t


def mask_value_for_key(key: str, value):
    """Key-aware masking: a value stored under 'aadhaar' is masked even if it has odd formatting."""
    if isinstance(value, str) and any(k in key.lower() for k in SENSITIVE_KEYS):
        digits = re.sub(r"\W", "", value)
        return ("X" * max(len(digits) - 4, 0)) + digits[-4:] if digits else value
    return value


def mask_obj(o):
    if isinstance(o, str):
        return mask_pii(o)
    if isinstance(o, dict):
        return {k: mask_obj(mask_value_for_key(str(k), v)) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [mask_obj(i) for i in o]
    return o


# ---------- encrypted vault ----------
def _key() -> bytes:
    config.ensure_dirs()
    if not config.KEY_FILE.exists():
        config.KEY_FILE.write_bytes(_aesgcm().generate_key(bit_length=256))
    return config.KEY_FILE.read_bytes()


def vault_put(user_id: int, doc_id: int, data: bytes) -> str:
    d = config.VAULT / str(user_id)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{doc_id}.enc"
    nonce = os.urandom(12)
    p.write_bytes(nonce + _aesgcm()(_key()).encrypt(nonce, data, None))  # AES-256-GCM
    return str(p)


def vault_get(path: str) -> bytes:
    raw = open(path, "rb").read()
    return _aesgcm()(_key()).decrypt(raw[:12], raw[12:], None)


# ---------- consent and deletion ----------
def give_consent(user_id: int) -> None:
    db.x("update users set consent_at=datetime('now'), consent_version=? where id=?", (CONSENT_VERSION, user_id))
    db.audit(user_id, "user", "consent_given", {"version": CONSENT_VERSION})


def has_consent(user_id: int) -> bool:
    r = db.q("select consent_at from users where id=?", (user_id,))
    return bool(r and r[0]["consent_at"])


def delete_all_data(user_id: int) -> dict:
    """'Delete all my data': rows, encrypted files and chat history. The audit log keeps one anonymous tombstone."""
    counts = {}
    for t, col in [("followups", "user_id"), ("status_events", "user_id"), ("applications", "user_id"),
                   ("documents", "user_id"), ("messages", "user_id"), ("profiles", "user_id"),
                   ("audit", "user_id"), ("sessions", "user_id")]:
        counts[t] = db.x(f"delete from {t} where {col}=?", (user_id,), rowcount=True)
    shutil.rmtree(config.VAULT / str(user_id), ignore_errors=True)
    db.x("delete from users where id=?", (user_id,))
    db.x("insert into audit(ts,user_id,actor,event,detail) values(datetime('now'),0,'system','user_data_deleted',?)",
         ('{"note":"all data of one user deleted on request"}',))
    return counts
