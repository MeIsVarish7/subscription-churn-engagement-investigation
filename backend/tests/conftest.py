import os
import tempfile
from pathlib import Path

# isolate every test run: temp data dir, no real MongoDB unless TEST_MONGODB_URI is provided
_tmp = tempfile.mkdtemp(prefix="subscope-tests-")
os.environ["SUBSCOPE_DATA_DIR"] = _tmp
os.environ.pop("MONGODB_URI", None)
os.environ.pop("MONGODB_DATABASE", None)
os.environ["SUBSCOPE_SQLITE_PATH"] = str(Path(_tmp) / "test.sqlite")

import pandas as pd  # noqa: E402
import pytest  # noqa: E402


def make_files(contracts, invoices=None, payments=None, usage=None, tickets=None, customers=None, plans=None, responses=None):
    f = {"user_subscriptions.csv": pd.DataFrame(contracts, columns=["user_subscription_id", "user_id", "subscription_id", "start_date", "end_date", "status"])}
    if invoices is not None:
        f["billing_invoices.csv"] = pd.DataFrame(invoices, columns=["invoice_id", "user_subscription_id", "invoice_date", "total_amount", "status"])
    if payments is not None:
        f["payments.csv"] = pd.DataFrame(payments, columns=["payment_id", "user_subscription_id", "payment_date", "amount"])
    if usage is not None:
        f["activity_log.csv"] = pd.DataFrame(usage, columns=["activity_id", "user_id", "activity_date", "activity_type"])
    if tickets is not None:
        f["support_tickets.csv"] = pd.DataFrame(tickets, columns=["ticket_id", "user_id", "created_date", "status", "subject"])
    if responses is not None:
        f["ticket_responses.csv"] = pd.DataFrame(responses, columns=["response_id", "ticket_id", "response_date"])
    if customers is not None:
        f["users.csv"] = pd.DataFrame(customers, columns=["user_id", "email", "user_name", "registration_date"])
    if plans is not None:
        f["subscriptions.csv"] = pd.DataFrame(plans, columns=["subscription_id", "subscription_name", "price"])
    return f


@pytest.fixture
def mk():
    return make_files


@pytest.fixture(scope="session")
def sample_result():
    from app.pipeline import ingest
    from app.pipeline.run import process
    return process(ingest.read_sample_zip())
