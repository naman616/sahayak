# PLAN

Goal: a helper that interviews a citizen on a phone, matches Indian government schemes with a deterministic rules engine, checks papers, prepares the application for review (never submits), shows where to go, and tracks the outcome. Maharashtra first, central schemes included.

The README explains how it works and how to run it. This file records the design and the order it was built in.

## Architecture
| Part | Files | Notes |
|---|---|---|
| Pages | `web/` | Flask, server-rendered, phone-first, one CSS file, a little JavaScript. Marathi, Hindi, English. |
| Config, data | `sahayak/config.py`, `db.py` | SQLite (WAL) in `data/`, settings from `.env` |
| Privacy | `security.py` | PII masking, AES-256-GCM vault, consent, delete-all |
| Rules engine | `rules.py`, `matcher.py` | Structured rules, versioned. Decides eligible / not eligible / needs answers / not checked. No LLM. |
| Scheme data | `schemes_seed.py`, `schemes_seed2.py`, `schemes.py` | 44 schemes, each with source URL and date checked. Unverified ones can never be "eligible". |
| Interview | `interview.py` | Asks only what can still change a result. Reads typed answers (units, monthly income, three languages). |
| Agent | `agent.py`, `llm.py`, `tools.py` | Plain loop, 12 tools, step and cost caps, audit log. Anthropic or mock behind one interface. |
| Papers | `documents.py` | Reads txt/text-PDF, finds mismatches, expiry, missing papers. Treats text as untrusted. |
| Forms | `forms.py`, `form_runner.py` | Pre-fill with review. Playwright fills, then hands over. Refuses password, OTP, captcha, submit. |
| Tracker | `tracker.py` | Status, reminders, rejection explanation, complaint drafts |
| Where to go | `places.py` | Office types per scheme, map links (no stored addresses) |
| Practice portal | `portal/mock_portal.py` | Login, OTP, captcha, form, status. Local only. |
| Project site | `scripts/build_site.py`, `docs/` | Static site for GitHub Pages, generated from the scheme data |

## Order it was built in
1. Schema, rules engine, masking, with tests
2. Research and load schemes from official pages (what could not be confirmed is marked unverified)
3. Agent loop and interview
4. Paper checking
5. Practice portal and form filling
6. Tracker and complaint drafts
7. Where-to-go guidance, Maharashtra land units, grouped questions
8. Second batch of schemes and a re-check of every unverified one against official sources
9. Phone-first web app (replaced the first Streamlit screens)
10. Bug hunt, security fixes, project site, license, README

## Hard rules (where enforced)
- The model never decides eligibility: only `rules.py` produces statuses, and `agent.py` corrects model text that disagrees.
- No captcha, OTP, password or submit: `form_runner.py` guard, with a test.
- Masking on screen, in the audit log and at the model boundary: `security.mask_obj`, applied in `llm.py` and `db.audit`.
- Untrusted files: never treated as instructions, flagged by `documents.py`, with `tests/test_injection.py`.
- No promises or fees: `guard_text` in `agent.py`.
- Nothing tested against real government sites.
