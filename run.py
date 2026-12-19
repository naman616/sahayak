"""One command: `python run.py`. Installs the browser if needed, starts the mock portal and the app."""
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    if not (ROOT / ".env").exists():
        (ROOT / ".env").write_text((ROOT / ".env.example").read_text())
    try:
        import playwright, cryptography, flask, waitress, pypdf, dotenv  # noqa: F401
    except ImportError:
        print("Installing requirements...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])
    r = subprocess.run([sys.executable, "-c", "from playwright.sync_api import sync_playwright as s\n"
                        "p=s().start(); print(p.chromium.executable_path); p.stop()"], capture_output=True, text=True)
    if r.returncode or not Path(r.stdout.strip().splitlines()[-1]).exists():
        print("Installing the Chromium browser used to fill forms (one time)...")
        subprocess.check_call([sys.executable, "-m", "playwright", "install", "chromium"])
    from sahayak import portal_ctl
    portal = portal_ctl.ensure_portal()
    sys.path.insert(0, str(ROOT))
    from web.__main__ import free_port
    port = free_port(int(os.environ.get("PORT", "8501")), "127.0.0.1")
    os.environ["PORT"] = str(port)  # the app picks the same port, even if an old copy is still running on 8501
    print(f"Mock portal (testing only): http://127.0.0.1:5055   App: http://localhost:{port}")
    threading.Timer(2.5, webbrowser.open, args=(f"http://localhost:{port}",)).start()
    try:
        subprocess.run([sys.executable, "-m", "web"], cwd=str(ROOT))
    finally:
        if portal:
            portal.terminate()


if __name__ == "__main__":
    main()
