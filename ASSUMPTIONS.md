# Assumptions and things not verified

Read this before trusting any result. Always confirm on the official portal before applying.

## Schemes marked UNVERIFIED (never shown as "eligible")

40 of the 44 schemes are verified. On 18 Dec 2026, 15 schemes that were unverified were re-checked against official sources and are now verified. The sources are listed in `research/verification_2026-12-18.md`. These 4 remain unverified:

| Scheme | Why |
|---|---|
| adip | The criteria are official (DEPwD), but the approval ran only to 31.03.2026 and no continuation was found. |
| pms-sc (post-matric scholarship SC) | PIB confirms SC students and the Rs 2.5 lakh income limit, but the cycle ended in FY 2025-26 and no continuation was confirmed. |
| magel-tyala-shettale | No official page found. The land minimum is 0.60 ha (old rule) or 0.20 / 0.40 ha (secondary sites). |
| pm-yasasvi | The app does not ask the school class or the school type, which decide the track. |

## Limits of the re-checked schemes

- Some rules could not be modelled, so the app's answer can differ from the office's:
  - Sanjay Gandhi Niradhar: only widowed, divorced or deserted women and people with disability are modelled. Orphans and people with serious illness are not.
  - Ramai Awas: 15 years living in Maharashtra.
  - Vayoshri: no similar aid in the last 3 years.
  - Lek Ladki: the family-planning certificate for a second child.
  - PM Vishwakarma: no loan from a similar scheme in the last 5 years.
  - Gopinath Munde: the extension to landless farm workers.
- These rest on official pages, but not on the full GR text:
  - Namo Shetkari: the Economic Survey says PM-KISAN families get Rs 6,000.
  - Vayoshri: district collector pages only.
  - MSRTC concessions: an official table whose date is not shown.
- Disability pension: the Cabinet changed it on 14 Oct 2026 (40% disability, from birth, Rs 375). Offices may use the old 80% rule until the new guidelines come out.
- Ladki Bahin is described as open for new applications because a user said so on 18 Dec 2026. No official notice was checked.
- When the app starts, it refreshes schemes from the release. A scheme edited in Admin is never overwritten.

## Other notes

- APY: the tax rule is about the person, but the app asks about the family.
- JSY amounts differ between PIB and NHM. Maharashtra is assumed to be a "high performing" state because it is not on the PIB low-performing list.
- e-Shram: current official page says age 16 and above; older material said 16-59.
- Questions about solar, craft trade and a girl born after April 2023 are new and only asked when a verified scheme needs them.

## Where to go (offices)

- No office address, phone number or opening hours is stored. Each office type becomes a Google Maps search for the typed taluka and district, or "near me" using the phone's own location. The result is not official.
- Which offices handle which scheme (`sahayak/places.py`) is from the scheme pages and general practice. Local practice can differ.
- The taluka is typed by the user. There is no checked list of talukas.

## Conflicting sources (the choice made is written in each scheme's verification note)

- KCC limit: Rs 3 lakh or Rs 5 lakh for 2026-27. The Rs 3 lakh figure is used.
- Ladki Bahin age limit: 60 in the original GR, 65 on the portal. Portal figure used. Whether it is open for new applications is unknown.
- PMMVY deadline to apply: 730 vs 270 days in different sources. Ministry guidance used.
- PM-JAY: the 70+ rule is confirmed. The SECC-listed-family route could not be read.

## Research limits

- myscheme.gov.in returned 403 to automated reading. pmjay.gov.in, nsap.nic.in and pmayg.nic.in could not be reached. Rules came from PIB releases, ministry PDFs, and official portals that did load.
- Scheme rules change often. Each scheme has a "last verified" date. Use the Admin screen to re-verify.

## Modelling choices

- Benefit tiers (used for ranking) are an editorial guess, not an official figure.
- Document validity periods (for "expired certificate") are assumed per document type.
- Follow-ups at 7, 21 and 45 days and a "stuck" threshold of 30 days are assumed, not official service levels.
- How-to text for getting documents (Aaple Sarkar, Mahabhulekh, Swavlamban and others) is general guidance and not checked against each office's current process.
- PMAY: the house situation is simplified to a few answers.
- EBC scholarship "first two children" is asked as a question.
- PMUY: the listed-group field is simplified.
- "Cannot be combined" flags only cover pairs found in the researched guidelines.

## How typed answers are read

- Land: 1 acre = 0.4047 hectare and 1 guntha = 0.01012 hectare (40 guntha = 1 acre). "2 acre 20 guntha" adds up. A number with no unit means hectares.
- Income is asked per year. If the answer says per month ("महिन्याला", "per month", "monthly"), it is multiplied by 12.
- Negative numbers, "1e9" style numbers and impossible values (more than 1,000 hectares, more than 100% disability, a future birth date) are refused and the question is asked again.
- A two-digit year ("12/6/90") uses the latest century that is not in the future.
- An application that was sent cannot be edited, approved again or started again for the same scheme. A rejected one can be applied for again.
- The admin screen locks an address for ten minutes after five wrong PINs, and an admin login lasts 30 minutes.

## Technical limits

- The screens are in Marathi, Hindi and English, but scheme names, benefit text, rule text, document names and form-field labels are English only.
- The Read aloud button uses the phone's own voice. It only works if the phone has a Marathi or Hindi voice installed.
- The browser that fills a form opens on the computer that runs the app, so filling works for a helper at a computer, not on the phone itself.
- There is no user login. A person is recognised by a cookie in their browser, so clearing the cookie loses access to their data on that computer (it can still be removed by deleting the data folder).

- No OCR: photos and scanned images are not read. Only .txt and text-based PDF files work.
- Scheme text is English only. The interview and screens are in English, Hindi and Marathi.
- The practice portal is a stand-in. Real portals have different fields and may change. Field mappings for real portals are not verified.
- The mock assistant is rule-based and used when no API key is set. Claude mode was written to the same tool protocol but not run in tests (no key was available).
- Data lives in local SQLite and files. Not hardened for multi-user deployment.
