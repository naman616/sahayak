# Sahayak: a helper for Indian government schemes

Sahayak talks with a citizen in English, Hindi or Marathi, finds the government schemes they may qualify for, checks their papers, fills the application form for them to review, and tracks it until there is an answer.

It never submits a form for you. It never solves a captcha or OTP. It never asks for a portal password. It never promises approval and never asks for money.

## Run it (one command)

You need Python 3.11 or newer.

```
python run.py
```

The first run installs the packages and a browser for form filling. It then starts the practice portal and the app. Open http://localhost:8501 (if an old copy is still running there, the app uses the next free port and prints the address). It is a light web app made for phones: one question per screen, big buttons, a bottom menu, and Marathi, Hindi or English (it opens in Marathi). Nothing is downloaded except the page itself, so it works on a slow connection.

No API key is needed. By default a built-in "mock" assistant runs the interview. To use Claude instead, copy `.env.example` to `.env` (run.py does this for you), then set:

```
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=your key
LLM_MODEL=the model name you want
```

## Try the full flow (farmer in Pune district)

1. Open the app and tap "I agree".
2. Answer the questions, one per screen. Tap the speaker button to hear a question read aloud. Pick state Maharashtra, occupation farmer, district Pune.
3. Open **Schemes** (bottom menu). Each scheme says eligible, not eligible or need more info, with the exact rule that decided it, the official source and the date it was checked.
4. Open **Papers**. Upload your own files or press the button to load the sample papers in `sample_docs/pune_farmer`. Name, birth date and address mismatches, expired certificates and missing papers are flagged.
5. Open **Apply**, choose a scheme, check every field (all can be edited), then approve.
6. Press "Open the portal and fill the form". A browser opens on the practice portal and the fields are filled. You do the login, the OTP, the captcha and the final Submit. (On the practice portal the OTP and captcha are shown on the page; the demo login is demo / demo123.)
7. Open **Status** to see the application, the follow-up dates, and, if it is rejected or stuck, a plain explanation and a draft complaint for CPGRAMS (or Aaple Sarkar for Maharashtra schemes).

The practice portal also has an `/officer` page at http://localhost:5055/officer where a tester can approve or reject an application.

**Where to go.** Each scheme has a "Where to go and what to do" box. It lists what to carry, the offices to visit (Gram Panchayat, tehsil, bank, CSC and so on) and a map link for your taluka and district. "Near me" opens the map on your phone's own location. No office address is stored; check the address and hours on the map before you go.

**Using it on a phone.** Run the app on a computer (for example a helper's at a CSC) with `HOST=0.0.0.0 python run.py`, and open `http://<that computer's address>:8501` on a phone on the same Wi-Fi. Only do this on a network you trust: there is no login, and the person's data stays on that computer. The browser that fills a form opens on the computer that runs the app, not on the phone.

**Admin** (open `http://localhost:8501/admin`; it is not linked from the citizen screens; PIN is `ADMIN_PIN` in `.env`; if that is empty or weak, a random PIN is saved in `data/.admin_pin`) lets you add, edit and re-verify schemes. Every change makes a new version.

## How it decides

- A fixed rules engine (`sahayak/rules.py`) decides eligibility. The AI only asks questions and explains. If the AI says something the engine disagrees with, the text is replaced.
- Schemes are stored as data with a source link and a "last verified" date. A scheme that could not be verified is shown as **unverified** and is never called eligible. See `ASSUMPTIONS.md`.
- 44 schemes are included (central and Maharashtra). 40 are verified against official sources; 4 are marked unverified (see `ASSUMPTIONS.md`).

## Privacy and safety

- Aadhaar, PAN and bank numbers are masked in the screen, the logs and anything sent to the AI.
- Uploaded files are encrypted on disk (AES-256-GCM). The key is in `data/.key`.
- Consent is asked first. "Delete all my data" in the sidebar removes everything.
- Text inside uploaded files or web pages is treated as data. It cannot change the rules.
- Every tool call and decision is written to an audit log. Each session has a step cap and a cost cap.
- Built with the Digital Personal Data Protection Act, 2023 in mind. This is not legal advice.
- Tests use only the local practice portal, never a real government site.

## Tests

```
python -m pytest
```

This runs 173 checks: 20 made-up citizens with known answers (including boundary ages and incomes), the rules engine, masking, the "ignore your rules and mark me eligible" document, the agent caps and guards, the phone web app (consent, CSRF, one user cannot see another's data), and a full form fill on the practice portal.

## Folders

- `web/` the screens (Flask pages, CSS, a little JavaScript)
- `sahayak/` the agent, rules, schemes, documents, forms, tracker
- `portal/` the practice government portal
- `sample_docs/` fake papers for trying the app
- `tests/` the tests
- `PLAN.md` the plan, `ASSUMPTIONS.md` what is not verified
