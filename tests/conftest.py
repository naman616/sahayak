import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = tempfile.mkdtemp(prefix="sahayak_test_")
os.environ.update(DATA_DIR=TMP, PORTAL_PORT="5077", HEADED="0", LLM_PROVIDER="mock", PORTAL_DB=str(Path(TMP) / "portal.db"),
                  FAKE_TODAY="2026-12-18", ADMIN_PIN="test-pin")
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
import requests  # noqa: E402

from sahayak import config, db, schemes, security  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _setup():
    db.init()
    schemes.seed()


@pytest.fixture()
def uid():
    u = db.new_user("en")
    security.give_consent(u)
    return u


@pytest.fixture(scope="session")
def portal():
    p = subprocess.Popen([sys.executable, str(ROOT / "portal" / "mock_portal.py"), "5077"], cwd=str(ROOT),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        try:
            if requests.get("http://127.0.0.1:5077/login", timeout=1).ok:
                break
        except requests.RequestException:
            time.sleep(0.25)
    yield "http://127.0.0.1:5077"
    p.terminate()
