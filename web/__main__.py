"""python -m web  -> http://localhost:8501 (or the next free port)."""
import os
import socket

from . import create_app


def free_port(start: int, host: str) -> int:
    """The wanted port, or the next free one, so an old copy still running never stops a new start."""
    for port in range(start, start + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise SystemExit(f"No free port between {start} and {start + 19}. Close the other copy of the app.")


def main():
    host = os.getenv("HOST", "127.0.0.1")
    port = free_port(int(os.getenv("PORT", "8501")), host)
    app = create_app()
    from sahayak import config
    if config.admin_pin_source() == "random":   # tell the owner where the admin PIN is (never print the PIN itself)
        config.admin_pin()
        print(f"  Admin screen (/admin): ADMIN_PIN in .env is empty or weak, so a random PIN was made. Read it in {config.DATA_DIR / '.admin_pin'}\n", flush=True)
    print(f"\n  Sahayak is running.  Open  http://localhost:{port}\n  (press Ctrl+C to stop)\n", flush=True)
    try:
        from waitress import serve  # a real server: no development warning, handles several phones at once
        serve(app, host=host, port=port, threads=8, ident="sahayak")
    except ImportError:
        app.run(host=host, port=port, threaded=True)


if __name__ == "__main__":
    main()
