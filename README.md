# Subscope
### Subscription Churn & Engagement Investigation

**People subscribe. People leave. But why?**

Subscope is a full-stack analytics application that turns messy subscription data into meaningful insights about customer engagement, renewals, cancellations and support activity.

No random AI predictions. No misleading statistics. Just data-backed insights you can actually investigate.

## What does it do?

- Cleans inconsistent and duplicate customer records.
- Reconciles subscription and billing periods.
- Investigates customer usage and support activity.
- Compares renewed and cancelled subscriptions.
- Identifies customers who may need a risk review.
- Provides interactive dashboards, filters and detailed records.
- Supports personal datasets through an authenticated workspace.

## A quick example

Imagine you run a subscription-based streaming service.

Some customers use your service regularly, while others barely use it, raise support tickets or eventually cancel.

Upload your data to Subscope and investigate whether these behaviours are associated with cancellation.

The application shows you the patterns, not guaranteed predictions.

## Tech Stack

| Technology | Purpose |
|---|---|
| React | Frontend |
| Tailwind CSS | User interface |
| Recharts | Data visualization |
| Python | Data processing |
| FastAPI | Backend and REST APIs |
| Pandas & NumPy | Data cleaning and analytics |
| MongoDB Atlas | Primary analytical database |
| SQLite | Local fallback and authentication |

## Getting Started

### Requirements

- Windows
- Python 3.12 recommended
- Git, if cloning the repository
- MongoDB Atlas account (optional)

### Installation

Clone the repository:

```bash
git clone https://github.com/MeIsVarish7/subscription-churn-engagement-investigation.git
cd subscription-churn-engagement-investigation
```

Install dependencies:

```powershell
.\setup.bat
```

Launch the application:

```powershell
.\start.bat
```

Open http://127.0.0.1:8000 in your browser.

No separate frontend server is required.

## Try it out

**Demo Mode:** Explore the built-in synthetic subscription dataset without creating an account.

**Personal Workspace:** Register or log in to upload and investigate your own datasets.

## CSV Upload Requirements

Subscope supports individual CSV files, multiple related CSV files and ZIP archives containing CSV files, with a maximum upload size of 60 MB.

For a simple flattened subscription-period CSV, include the following fields:

| Column | Required | Example |
|---|---|---|
| customer_id | Yes | C001 |
| period_start | Yes | 2025-01-01 |
| outcome | Yes | renewed |
| contract_id | No | S001 |
| period_end | No | 2025-02-01 |
| plan | No | Premium |
| usage_events | No | 35 |
| active_days | No | 18 |
| sessions | No | 24 |
| tickets | No | 2 |
| open_tickets | No | 1 |
| invoice_amount | No | 499 |
| days_since_activity | No | 3 |

### Example CSV

```csv
customer_id,period_start,outcome,plan,usage_events,tickets
C001,2025-01-01,renewed,Premium,35,0
C002,2025-01-01,cancelled,Basic,2,4
C003,2025-01-01,pending,Pro,15,1
```

### Keep in mind

- Use consistent customer IDs wherever possible.
- Use YYYY-MM-DD for dates.
- Supported outcome values are renewed, cancelled, pending and unknown.
- Use numeric values for usage, tickets and billing amounts.
- Do not invent values for missing information.
- Each row in a flattened CSV represents a customer-subscription billing period.
- Multiple related source files can also be mapped and reconciled through the upload wizard.

Missing optional information may limit certain analyses.

## Upload Workflow

Upload → Detect → Map → Validate → Process → Analyze

Subscope handles common data inconsistencies and reports records that cannot be safely processed.

## Dashboard Modules

| Module | What you can investigate |
|---|---|
| Overview | Main subscription and churn metrics |
| Cohorts | Renewal and cancellation patterns |
| Engagement | Product usage and activity |
| Support | Customer support behaviour |
| Risk Review | Transparent, rule-based risk groups |
| Explorer | Individual supporting records |
| Quality | Data corrections and quarantined records |
| Exports | Downloadable analytical results |

## MongoDB Configuration

The application works locally using SQLite. To enable MongoDB Atlas, configure the .env file:

```env
MONGODB_URI=your_mongodb_connection_string
MONGODB_DATABASE=subscription_churn
```

Verify the connection:

```powershell
.\check-mongo.bat
```

Rebuild the demo dataset:

```powershell
.\rebuild-demo.bat
```

MongoDB stores processed datasets in subscope_ collections. Different datasets are distinguished using unique dataset IDs.

Never commit your .env file or database credentials.

## Project Structure

```text
Subscope/
├── backend/       Python APIs and analytics
├── frontend/      React application
├── data/          Sample dataset
├── docs/          Technical documentation
├── setup.bat      Dependency installation
├── start.bat      Application launcher
├── test.bat       Automated testing
└── README.md
```

## Testing

Run the automated test suite:

```powershell
.\test.bat
```

## Documentation

- [Data Dictionary](docs/DATA_DICTIONARY.md)
- [Metric Definitions](docs/METRICS.md)
- [Risk Review Rules](docs/RISK_RULES.md)
- [Problem Statement Requirements](docs/TEACHER_REQUIREMENTS.md)
- [Project Verification](docs/VERIFICATION.md)

## Limitations

Subscope investigates historical associations. Risk groups are based on transparent rules rather than guaranteed predictions of future customer behaviour.

The quality of the results depends on the quality and completeness of the uploaded data.

---

**Less guessing. More understanding.**

Built to make subscription analytics understandable, transparent and actionable.
