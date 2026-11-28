# Review-group rules

Rule-based triage for **pending** subscriptions. It is **not** a probability or a prediction.

Features are measured strictly **before each record's cutoff** (the period end, or the data cut-off for the open period). A test
verifies that adding events dated after the cutoff does not change any feature.

| Rule | Points | Definition |
|---|---|---|
| Inactivity | +1 / +2 | Days since last recorded activity: 90-179 days = 1, 180+ = 2. If the customer has telemetry but no activity since the subscription began, days since start are used. |
| Declining activity | +2 | Events in the last 90 days <= 50% of the preceding 90 days, with at least 3 events in the earlier window. |
| Frequent support contact | +1 / +2 | 2-3 tickets in the last 90 days = 1; 4+ = 2. |
| Unresolved tickets | +1 | A ticket created before the cutoff is still open in the extract (necessarily open at the cutoff). |
| Billing adjustments | +1 | A negative invoice/payment amount in the last 90 days. |

Cancellation-request tickets are displayed but **not scored** (they are the intent itself).

| Group | Rule |
|---|---|
| High | score >= 3 (two or more independent signals) |
| Moderate | score = 2 |
| Low | score 0-1 |
| Insufficient | usage telemetry exists in the dataset but not for this customer; or fewer than two signal families are available (usage, support, billing); or the subscription is under 60 days old at the cutoff |

The thresholds are wide (90/180 days) because recorded activity in the sample is sparse (median gap about 60 days); 30/60 days would have flagged most customers.
Thresholds were set from the activity distribution and domain reasoning **before** looking at outcomes, and are constants in `backend/app/pipeline/risk.py`.

## Backtest (shown on the Risk Review page)

For past periods with a known outcome, the page reports each group's cancellation rate, its ratio to the overall rate and its share of all cancellations.
On the bundled sample the separation is **modest** (high/moderate groups cancel at about the overall rate), which the page states in words. For that reason **no predictive model is included**; the grain and leakage-safe cutoff make adding and validating one straightforward.
