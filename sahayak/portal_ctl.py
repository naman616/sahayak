"""Start/stop the local MOCK portal (Flask) next to the app."""
import subprocess
import sys
import time

import requests

from . import config


def portal_up() -> bool:
    try:
        return requests.get(config.PORTAL_URL + "/login", timeout=1).status_code == 200
    except requests.RequestException:
        return False


def ensure_portal():
    """Returns the Popen we started, or None if it was already running."""
    if portal_up():
        return None
    import os
    env = dict(os.environ, PORTAL_DB=str(config.DATA_DIR / "portal.db"))
    p = subprocess.Popen([sys.executable, str(config.ROOT / "portal" / "mock_portal.py"), str(config.PORTAL_PORT)],
                         cwd=str(config.ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        if portal_up():
            return p
        time.sleep(0.25)
    raise RuntimeError("Mock portal did not start")
