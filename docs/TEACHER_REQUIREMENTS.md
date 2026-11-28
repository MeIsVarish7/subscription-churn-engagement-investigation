# The teacher's problem statement, point by point

> *Develop a practical version using a manageable dataset... customer IDs and billing periods are inconsistent... investigate usage patterns associated with renewal or cancellation.*

| Requirement | Where it is delivered |
|---|---|
| Use a small set of relevant data files / saved data source | 10 of the sample's CSV files are auto-detected and used (subscriptions, plans, users, invoices, payments, tickets, ticket responses, activity log, API keys, API requests); the rest are ignored. Source: existing MongoDB collections or the bundled ZIP. |
| Correct common data problems | Data Quality page: 19+ logged corrections (5 date formats, status/case/whitespace, duplicate customers and subscriptions, orphan IDs, negative amounts, undated rows) with before/after examples; quarantine with reasons. |
| Reconcile customer-period records | Grain = customer x subscription x monthly billing period; duplicates merged, invoices re-pointed, orphans quarantined; "original vs reconciled" IDs in the customer drawer. |
| Calculate usage and support indicators | Engagement and Support pages; allocated usage/tickets with conservation tests. |
| Compare renewal cohorts | Cohort Analysis: retention heatmap by start quarter, by plan, by month, by subscription age. |
| Transparent risk-review groups, not predictions as certainty | Risk Review: documented rules, plain-language reasons per customer, backtest, explicit "not a prediction" wording; no model shipped. |
| Store and query the processed data | MongoDB `subscope_*` collections (SQLite fallback); indexed customer lookups, filtered exports. |
| Clear dashboard or charts; inspect supporting records | 8-section dashboard with global filters; Customer Explorer with drawer (periods, invoices, tickets, source IDs). |
| At least three useful summary measures + short interpretation | Overview shows 8 KPIs, a renewed-vs-cancelled comparison table and an auto-generated "What the data says" section with caveats. |
