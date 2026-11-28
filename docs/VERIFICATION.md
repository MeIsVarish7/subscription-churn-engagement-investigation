# Verification record

What was actually run before delivery, and what was **not**.

## Automated tests: 57 (`test.bat`, or `cd backend && python -m pytest tests -q`)

| Suite | Tests | Covers |
|---|---|---|
| `test_pipeline.py` | 26 | Date formats and day-first evidence; ID normalisation; period construction and outcomes on hand-computed examples (cancelled, active, unknown, month-end starts); pending/unknown excluded from rates; duplicate-customer merge rules (same email + different name NOT merged; conflicting registration dates NOT merged; ID-normalisation collisions NOT merged); orphan IDs quarantined with a suggestion but not repaired; duplicate subscriptions merged without inflating invoices; every quarantine reason; usage split across concurrent subscriptions with conserved totals; missing usage is not zero; events outside the subscription window; negative amounts; **no future leakage** into risk features; cancellation tickets not scored; rule points and groups; period-ready CSV mode; sample-dataset ground truth and integrity checks |
| `test_store.py` | 11 | Dual-write verified (same content hash in MongoDB and SQLite); source collections untouched and only `subscope_` collections created; labelled fallback when MongoDB is down; **unverified fallback never served**; corrupted MongoDB copy falls back; idempotent re-processing; delete removes both copies; ownership on delete |
| `test_api.py` | 19 | Validation, bcrypt hashing, httpOnly/SameSite cookies, login throttle, CSRF header and cross-origin rejection; upload rejection (wrong type, empty, fake ZIP, path traversal, compression bomb, oversize); incompatible files explained; mapping validation; relational and flattened uploads end to end; **user isolation** (other user and anonymous get 404 on every endpoint); demo not deletable; failed processing reported; filter/pagination/sort consistency; input validation; CSV formula neutralisation; security headers |
| `test_live_mongo.py` | 1 | Round trip on a **real MongoDB server** (runs only if `TEST_MONGODB_URI` is set) |

Result in a clean virtual environment built from `requirements-dev.txt`: **56 passed, 1 skipped** (live-Mongo test, no server configured); the live test **passed** against a real MongoDB 4.2.15 server.

## Browser end-to-end (Playwright, 16 checks, zero console errors)
Landing to demo; filter narrows records (115,416 to 28,939 for one plan); customer drawer and source-ID tab; protected-route redirect; password-confirmation mismatch blocked; registration; six-step upload of a ZIP (6 files auto-detected and mapped); dashboard and Data Quality for the upload; flattened CSV with "not available" analyses explained and Support page in its unavailable state; anonymous visitor cannot open a private dataset; delete; mobile layout. Run in both MongoDB mode and SQLite-only mode (clean copy).

## Failure drill
MongoDB was killed under a running server: the UI label changed to *"MongoDB unavailable - displaying verified local fallback data"*, all figures stayed identical (115,416 periods, 109,740 renewed), and the app returned to *MongoDB (primary)* automatically once the server came back.

## Sample dataset results (as displayed)
115,416 customer-periods; 3,386 customers; 5,676 subscriptions; 113,635 with known outcome (109,740 renewed, 3,895 cancelled); 1,656 pending; 125 unknown; 4,216 records quarantined; 19 distinct corrections; 101 duplicate customers and 119 duplicate subscription rows merged; 5 integrity checks passed. Processing about 11 s. The dataset content fingerprint is identical whether the source is MongoDB collections or the ZIP.

## Defects found by this testing and fixed
Content Security Policy blocked inlined fonts; an incompatible upload raised a server error instead of an explanation; the storage fingerprint differed after a SQLite round trip for datasets with an all-empty column (would have wrongly refused to serve data); 27 separate "Unknown plan" rows; and a first comparison that treated a timing artefact as a behavioural difference (now re-checked within billing month).

## NOT verified
* Your MongoDB Atlas cluster (no access from the build environment). Run `check-mongo.bat`.
* Execution of the `.bat` launchers on Windows (build environment is Linux). Their Python equivalents were run.
* Browsers other than Chromium; Python versions other than 3.12.
