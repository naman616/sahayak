"""Entry point: `python app.py` (same as `python -m web`). The screens live in the web/ folder."""
from web import create_app
from web.__main__ import main

app = create_app  # for WSGI servers: `waitress-serve --call app:app`

if __name__ == "__main__":
    main()
