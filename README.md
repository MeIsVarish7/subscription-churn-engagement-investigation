# Subscope

**Understand engagement. Investigate churn. Improve retention.**

Subscope is a working analytics application for the mini-project *Subscription Churn and Engagement Investigation*.
It reconciles subscription, billing, usage and support records into one validated **customer-period** table, compares
renewal cohorts, shows usage and support indicators for renewed versus cancelled subscriptions, and gives
**transparent, rule-based review groups** without presenting predictions as certainty.

* Shared **live demo** (no login) built from the bundled sample database
* **Login / registration** and **private CSV or ZIP uploads** per user, through a six-step guided workflow
* **MongoDB is the primary analytical database**; **SQLite** stores accounts/ownership and a *verified* fallback copy
* Eight dashboard sections: Overview, Cohort Analysis, Engagement, Support, Risk Review, Customer Explorer, Data Quality, Exports

---

## 1. Run it on Windows (VS Code)

Requirements: **Python 3.10 or newer** (from python.org, with *Add python.exe to PATH* ticked). Node.js is **not** needed: the web app is pre-built.

1. Unzip `Subscope-FINAL.zip` and open the folder in VS Code (**File > Open Folder**).
2. Double-click **`setup.bat`** (or run it in the VS Code terminal). It creates `.venv`, installs the pinned dependencies, creates `.env`, and builds the demo dataset (about 30 s).
3. Double-click **`start.bat`**. Your browser opens at `http://127.0.0.1:8000`.
4. Click **Explore Live Demo**, or **Create account** to upload your own files.

Without a MongoDB connection the app runs in **Local SQLite mode** and every feature works.

| File | Purpose |
|---|---|
| `setup.bat` | one-time install + demo build |
| `start.bat` | launch the app |
| `check-mongo.bat` | test your MongoDB connection and show what Subscope will do |
| `rebuild-demo.bat` | rebuild the demo (e.g. after adding MongoDB details) |
| `test.bat` | run the automated test suite |

Alternative (any OS): `python -m venv .venv`, activate it, `pip install -r requirements.txt`, `cd backend && python -m scripts.build_demo`, then `python run.py` from the project root.

## 2. Connect your MongoDB

1. Open `.env` and set the two values (see `.env.example`):
   ```
   MONGODB_URI=mongodb+srv://USER:PASSWORD@cluster0.xxxxx.mongodb.net/
   MONGODB_DATABASE=your_database_name
   ```
   URL-encode special characters in the password. In Atlas, allow your IP under *Network Access*, and give the user `readWrite` on that database.
2. Run **`check-mongo.bat`**. It lists your collections, shows which ones Subscope recognises as the sample schema, and checks write permission.
3. Run **`rebuild-demo.bat`**, then **`start.bat`**. The sidebar badge turns green: **MongoDB (primary)**.

What Subscope does with your database:

* **Reads** the existing sample collections (`users`, `user_subscriptions`, `subscriptions`, `billing_invoices`, `payments`, `support_tickets`, `ticket_responses`, `activity_log`, `apikeys`, `apirequests`) **read-only**. If they are not found, it uses the bundled ZIP instead.
* **Writes only** to collections prefixed `subscope_` (`subscope_customer_periods`, `subscope_billing_records`, `subscope_tickets`, `subscope_quarantine`, `subscope_quality_reports`, `subscope_risk_reviews`, `subscope_datasets`, `subscope_processing_runs`). It never drops, updates or deletes anything else.
* Footprint for the demo: about 35 MB compressed (fits the Atlas free tier).
* If your sample is not in MongoDB yet: `cd backend && python -m scripts.import_source` copies the CSVs in as new collections (it skips any collection that already exists).

**Fallback behaviour.** Every dataset is written to both MongoDB and SQLite and fingerprinted (row count + content hash). Every read is verified. If MongoDB is unreachable, the app serves the SQLite copy **only if it verifies**, and the UI says so: *"MongoDB unavailable - displaying verified local fallback data"*. A copy that fails verification is never served silently.

## 3. How the analysis works (short version)

* **Grain.** One row per *customer x subscription x monthly billing period*. Periods are monthly anniversaries of the subscription start, bounded by the real end date (the plan interval is month; invoices in the sample are sparse and cannot define the calendar).
* **Outcome.** `renewed` (the next period began), `cancelled` (final period of a cancelled subscription), `pending` (not finished by the data cut-off 2025-12-31) or `unknown` (status missing). **Rates use only renewed + cancelled.**
* **Reconciliation.** Duplicate customers are merged only when email *and* name match and registration dates do not conflict. Duplicate subscription rows are merged and their invoices re-pointed, so nothing is double counted. Unusable rows are **quarantined with a reason** rather than dropped. Missing usage is **not** zero.
* **Joins without inflation.** Usage and tickets are keyed by customer only, so each event is split equally across the customer's concurrently active subscriptions (weights sum to 1). A test proves allocated totals never exceed source totals.
* **No future leakage.** Review-group features use only events dated before each period's cutoff.
* **Honest statistics.** Rates carry Wilson intervals and small-sample flags (n<30 insufficient, n<100 caution). Renewed-vs-cancelled comparisons use contract-clustered intervals **and** are re-checked within the same billing month, because cancellations pile up late in this dataset's window.

Full definitions: [`docs/METRICS.md`](docs/METRICS.md), [`docs/RISK_RULES.md`](docs/RISK_RULES.md), [`docs/DATA_DICTIONARY.md`](docs/DATA_DICTIONARY.md). Mapping to the teacher's brief: [`docs/TEACHER_REQUIREMENTS.md`](docs/TEACHER_REQUIREMENTS.md). Test evidence: [`docs/VERIFICATION.md`](docs/VERIFICATION.md).

## 4. Uploading your own data

*Sign in, then Workspace > Add data.* Steps: **Upload > Detect > Map > Validate > Process > Analyze**.

Accepted: one flattened CSV, several related CSVs, or ZIPs of CSVs (60 MB limit, ZIPs are read in memory and checked for unsafe paths and compression bombs).

* **Relational set** - a subscriptions file (customer ID + start date required; end date and status strongly recommended) plus any of: plans, customers, invoices, payments, usage events, tickets, ticket responses. Column names are auto-detected; you can override every mapping.
* **Customer-period CSV** - one row per customer and billing period with `customer_id`, `period_start`, `outcome` and optional `plan`, `usage_events`, `tickets`, ...
* Anything optional you leave out switches that analysis to a clear *"not available"* state; the rest still works.
* Your datasets are private: other users (and anonymous visitors) get *not found*. You can download or delete them from the workspace.

## 5. Project layout

```
backend/app/pipeline   cleaning, schema detection, reconciliation, risk rules
backend/app/analytics  KPIs, cohorts, engagement, support, risk (pure functions)
backend/app/db         mongo.py, sqlite.py, store.py (dual-write + verified reads)
backend/app/api        auth, datasets, analytics routes
backend/scripts        build_demo, verify_mongo, import_source
backend/tests          57 automated tests
frontend/src           React + Tailwind + Recharts   (frontend/dist = built app)
data/sample            the original sample archive
```

Rebuilding the frontend (optional, needs Node 18+): `cd frontend && npm install && npm run build`.

## 6. Known limits (stated plainly)

* The bundled sample's usage telemetry is sparse (median 0 events per monthly period; 54% of dated events fall outside any subscription window) and its ticket volume is tiny. Signals are weak, and the Risk page shows exactly how weak. **No predictive model is shipped**, deliberately.
* Payments cannot be matched to invoices (no invoice ID, unrelated dates), so billing signals are limited to credits/refunds.
* The app was tested against a real MongoDB 4.2 server and an in-memory mock, **not** against your Atlas cluster. Use `check-mongo.bat` to confirm your connection.
* The `.bat` launchers were written for Windows but could not be executed in the Linux build environment; the equivalent Python commands were. If a launcher misbehaves, use the manual commands in section 1.
