import io
import random
import zipfile

import pandas as pd

from .conftest import make_files


def synthetic_files(n=80, seed=7):
    rnd = random.Random(seed)
    contracts, invoices, usage, tickets, customers, plans = [], [], [], [], [], [(1, "Starter", 10), (2, "Pro", 30)]
    for i in range(1, n + 1):
        sy, sm = 2024, rnd.randint(1, 6)
        start = f"{sy}-{sm:02d}-{rnd.randint(1, 28):02d}"
        cancelled = rnd.random() < 0.4
        end = f"2024-{min(12, sm + rnd.randint(2, 6)):02d}-{rnd.randint(1, 28):02d}" if cancelled else f"2025-{rnd.randint(1, 3):02d}-10"
        contracts.append((i, i, rnd.choice([1, 2]), start, end, "cancelled" if cancelled else "active"))
        customers.append((i, f"u{i}@x.com", f"User {i}", "2023-12-01"))
        invoices.append((i, i, start, "10", "issued"))
        for k in range(rnd.randint(0, 8)):
            usage.append((len(usage) + 1, i, f"2024-{rnd.randint(1, 12):02d}-{rnd.randint(1, 28):02d}", "login"))
        if rnd.random() < 0.15:
            tickets.append((len(tickets) + 1, i, f"2024-{rnd.randint(2, 11):02d}-05", "open", "billing"))
    usage.append((len(usage) + 1, 1, "2025-02-01", "login"))
    return make_files(contracts, invoices=invoices, usage=usage, tickets=tickets, customers=customers, plans=plans)


def to_csv_bytes(files):
    return {k: v.to_csv(index=False).encode() for k, v in files.items()}


def zip_bytes(files, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in to_csv_bytes(files).items():
            z.writestr(k, v)
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()
