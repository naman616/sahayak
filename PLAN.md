# PLAN

Goal: an agent that interviews a citizen, matches Indian government schemes with a deterministic rules engine, checks documents, pre-fills forms (never submits), and tracks the application.

## Architecture (all in `sahayak/`)
| Part | File | Notes |
|---|---|---|
| Config, DB | `config.py`, `db.py` | SQLite, one file in `data/` |
| Privacy | `security.py` | PII masking, Fernet-encrypted vault, consent, delete-all |
| Rules engine | `rules.py`, `matcher.py` | Structured, versioned rules. Decides eligible / not eligible / need more info / unverified. No LLM. |
| Scheme data | `schemes_seed.py`, `schemes.py` | 25 schemes, each with source URL + last verified date. Unverified ones can never be "eligible". |
| Interview | `interview.py` | Picks only questions that can still change an outcome. English, Hindi, Marathi. |
| Agent | `agent.py`, `llm.py`, `tools.py` | Plain loop, 12 tools, step + cost caps, audit log. Anthropic or Mock LLM behind one interface. |
| Documents | `documents.py` | Reads uploaded txt/pdf, finds mismatches, expiry, missing papers. Treats text as untrusted. |
| Forms | `forms.py`, `form_runner.py` | Pre-fill with review. Playwright fills, then hands over. Refuses password/OTP/captcha/submit. |
| Tracker | `tracker.py` | Status, follow-ups, rejection explanation, grievance drafts |
| Mock portal | `portal/mock_portal.py` | Login, OTP, captcha, form, status. Local only. |
| UI | `app.py` | Streamlit: Chat, My schemes, Documents, Application review, Tracker, Admin |

## Order
1. Schema, rules engine, masking + tests
2. Research and load 25 schemes (done from official pages; what could not be confirmed is marked unverified)
3. Agent loop, interview
4. Document checking
5. Mock portal + Playwright filling
6. Tracker, grievances
7. Full run in the browser, fix, README + ASSUMPTIONS

## Hard rules (where enforced)
- LLM never decides eligibility: only `rules.py` produces statuses; UI shows engine output.
- No captcha/OTP/password/submit: `form_runner.py` guard + test.
- Masking in UI, audit log and LLM calls: `security.mask_obj` is applied at the `llm.py` boundary and in `db.audit`.
- Untrusted files: wrapped, never executed as instructions, flagged by `documents.py`; test in `tests/test_injection.py`.
- No promises or fees: `guardrails` in `agent.py` rewrites such output.
