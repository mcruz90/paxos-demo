"""Erase one bounded batch of expired synthetic cases."""

import argparse
import os
from datetime import UTC, datetime

from storage.case_erasure import purge_locked_case
from storage.config import load_database_config
from storage.connection import checked_connection


def sweep_expired(conn, now: datetime, batch: int) -> int:
    if not 1 <= batch <= 1000:
        raise ValueError("batch must be between 1 and 1000")
    if now.utcoffset() is None:
        raise ValueError("now must have an explicit UTC offset")
    with conn.transaction():
        rows = conn.execute(
            "SELECT c.tenant_id,c.case_id FROM clearauth_cases c LEFT JOIN tenant_retention t "
            "ON t.tenant_id=c.tenant_id WHERE c.created_at <= %s - "
            "coalesce(t.retention_days,30) * interval '24 hours' "
            "ORDER BY c.created_at,c.tenant_id,c.case_id LIMIT %s FOR UPDATE OF c SKIP LOCKED",
            (now, batch),
        ).fetchall()
        for tenant, case_id in rows:
            purge_locked_case(conn, tenant, case_id, "expiry", now)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, default=100)
    args = parser.parse_args()
    config = load_database_config(os.environ)
    with checked_connection(config) as conn:
        erased = sweep_expired(conn, datetime.now(UTC), args.batch)
    print(f"Erased {erased} expired cases")


if __name__ == "__main__":
    main()
