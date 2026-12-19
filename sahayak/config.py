"""Settings from .env. Tests can override module attributes (DB_PATH, VAULT, ...)."""
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "sahayak.db"
VAULT = DATA_DIR / "vault"
KEY_FILE = DATA_DIR / ".key"

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "claude-sonnet-5-5")

MAX_STEPS_PER_TURN = int(os.getenv("MAX_STEPS_PER_TURN", "8"))
MAX_STEPS_PER_SESSION = int(os.getenv("MAX_STEPS_PER_SESSION", "250"))
MAX_COST_USD = float(os.getenv("MAX_COST_USD", "0.50"))
PRICE_IN = float(os.getenv("PRICE_IN_PER_MTOK", "3.0"))
PRICE_OUT = float(os.getenv("PRICE_OUT_PER_MTOK", "15.0"))

ADMIN_PIN = os.getenv("ADMIN_PIN", "change-me")
HEADED = os.getenv("HEADED", "1") == "1"
PORTAL_PORT = int(os.getenv("PORTAL_PORT", "5055"))
PORTAL_URL = f"http://127.0.0.1:{PORTAL_PORT}"


def today() -> date:
    """Today's date; FAKE_TODAY=YYYY-MM-DD lets tests pin the clock."""
    v = os.getenv("FAKE_TODAY")
    return date.fromisoformat(v) if v else date.today()


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    VAULT.mkdir(parents=True, exist_ok=True)
