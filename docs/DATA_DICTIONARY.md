# Customer-period table (`subscope_customer_periods` / `fb_periods`)

| Field | Meaning |
|---|---|
| period_key | `contract_id:period_index` - unique per dataset |
| customer_id | Reconciled customer ID (duplicates merged into the earliest ID) |
| merged_customer_ids | Original IDs of duplicate customer records merged into this one (`|`-separated) |
| contract_id | Reconciled subscription ID (source `user_subscription_id`) |
| source_contract_ids | Original subscription IDs including merged duplicates |
| plan | Plan name; `Unknown plan (ID not in plans file)` when the ID is invalid |
| period_index | 0-based monthly period number within the subscription |
| period_start / period_end | Period boundaries (end exclusive, cut at the subscription end date) |
| period_month, cohort_month, cohort_quarter | Calendar helpers for filters and cohorts |
| contract_start / contract_end / contract_status | Cleaned subscription facts (`active`, `cancelled`, `unknown`) |
| outcome | `renewed`, `cancelled`, `pending`, `unknown` |
| is_final | Last period of the subscription |
| concurrent_subs / shared_signal | Number of the customer's subscriptions active at period start; `true` when usage/tickets are shared |
| usage_observed | Customer has dated usage telemetry (otherwise usage fields are absent, not zero) |
| usage_events, active_days, sessions, api_requests, api_errors | Allocated usage measures |
| tickets, open_tickets, cancel_tickets, ticket_cats | Allocated ticket measures (`ticket_cats` = category weights) |
| invoices, invoiced_amount, payments_amount, billing_adjustments, invoice_status | Billing in the period |
| days_since_activity, events_recent, events_prior, tickets_90d, open_tickets_pre, cancel_tickets_pre, adjustments_90d, history_days | Pre-cutoff features used by the review rules |
| cutoff_date | Date up to which features were measured |
| risk_score, risk_group | Rule score and group (`high`, `moderate`, `low`, `insufficient`) |

Absent numeric fields mean **unknown**, never zero.

Other analytical collections: `subscope_billing_records` (every cleaned invoice/payment with its period placement: `in_period`, `outside_contract_term`, `undated`),
`subscope_tickets` (cleaned tickets with response timing), `subscope_quarantine` (excluded rows with reason and original values),
`subscope_quality_reports` (counts, corrections with before/after examples, decisions, integrity checks), `subscope_risk_reviews` (pending high/moderate queue), `subscope_datasets`, `subscope_processing_runs`.
