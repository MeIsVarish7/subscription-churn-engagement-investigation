# Metric definitions

All measures are computed from the **customer-period** table (one row per customer x subscription x monthly billing period).

| Measure | Definition |
|---|---|
| Billing period | Monthly anniversary window of a subscription: `[start + n months, start + (n+1) months)`, cut at the real end date. A start on the 31st uses the last day of shorter months. |
| Outcome | `renewed`: the next period began on or before the data cut-off. `cancelled`: final period of a subscription whose status is cancelled. `pending`: not finished by the cut-off (or still active). `unknown`: final period of a subscription with no usable status. |
| Eligible period | Outcome is `renewed` or `cancelled`. **Only eligible periods enter any rate denominator.** |
| Renewal rate | renewed / eligible. Cancellation rate = cancelled / eligible. Both shown with a Wilson 95% interval. |
| Small-sample flag | n < 30 "too few" (rate shown but marked unreliable); 30 <= n < 100 "small". |
| Customers | Distinct *reconciled* customer IDs having at least one valid period (duplicates merged). |
| Usage events | Dated activity-log events plus API requests (joined to customers through API keys) falling inside the period, allocated across concurrent subscriptions (see below). |
| Active days | Distinct dates with at least one allocated event in the period. Not additive across a customer's concurrent subscriptions. |
| Sessions | Activity-log events whose type matches login/sign-in/session. |
| Usage observed | The customer has at least one dated usage event anywhere in the dataset. Otherwise usage is **missing (not zero)** and excluded from usage averages. |
| Tickets | Dated tickets in the period, allocated like usage. Open = status in {open, pending, new, in progress, reopened, unresolved} in the extract. Cancellation-request tickets = subject contains "cancel". |
| First response (days) | First ticket response date minus ticket creation date (negative values discarded as invalid). |
| Time to last response | Proxy for resolution time (no resolved-at timestamp exists). |
| Invoiced amount | Sum of positive invoice amounts dated inside the period. Negative amounts are counted as billing adjustments, never as revenue. |
| Retention (cohorts) | Kaplan-Meier style: product over months of (1 - cancelled/at-risk), using eligible periods only. Cohort = quarter of subscription start. Cells with fewer than 30 at risk are hatched. |

## Allocation rule (prevents many-to-many inflation)

Usage and tickets carry only a customer ID. When the customer holds several subscriptions active on the event date
(39% of subscriptions in the sample overlap another one of the same customer), the event is split equally across them:
weight = 1 / number of matching subscriptions. Totals are conserved (tested). The filter *Single-subscription customers only* removes every shared record for a sensitivity check.
Events outside every subscription window are excluded from period usage, but still count for recency and 90-day trend features.

## Group comparisons

"Renewed vs cancelled" means of a measure use standard errors **clustered by subscription**. A difference is called *clear* only when its 95% interval excludes zero, and *robust* only when the gap also persists (same sign, at least half the size) when computed **within each billing month** (weighted by cancellations). Gaps that vanish within a month are labelled "likely timing effect". Wording is always associative, never causal.

## Data cut-off

The as-of date is the latest dated record in the dataset (2025-12-31 for the sample). It is displayed in the sidebar and in Data Quality.
