from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from storage.migrate import apply_migrations
from storage.retention_sweep import sweep_expired
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_postgres_foundation import MIGRATIONS, connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database

pytestmark = pytest.mark.postgres


def test_backfill_removes_default_and_checks_bounds(isolated_database):
    case = uuid4()
    with connection_for(isolated_database) as conn:
        apply_migrations(conn, MIGRATIONS[:8])
        insert = "INSERT INTO clearauth_cases(tenant_id,case_id,patient_ref) VALUES ('x',%s,'P')"
        conn.execute(insert, (case,))
        apply_migrations(conn, MIGRATIONS)
        assert conn.execute("SELECT data_origin FROM clearauth_cases").fetchone() == ("synthetic",)
        with pytest.raises(psycopg.errors.NotNullViolation), conn.transaction():
            conn.execute(insert, (uuid4(),))
        for days in (0, 366):
            with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
                conn.execute("INSERT INTO tenant_retention VALUES ('x',%s)", (days,))


def test_sweep_boundary_locked_case_and_exact_receipt(store_target):
    created = datetime(2026, 3, 1, tzinfo=UTC)
    first, other = uuid4(), uuid4()
    with connection_for(store_target) as conn:
        for tenant, case in (("default", first), ("custom", other)):
            conn.execute(
                "INSERT INTO clearauth_cases(tenant_id,case_id,patient_ref,data_origin,created_at)"
                " VALUES (%s,%s,'P','synthetic',%s)",
                (tenant, case, created),
            )
        conn.execute("INSERT INTO tenant_retention VALUES ('custom',31)")
    now = created + timedelta(days=30)
    with connection_for(store_target) as lock, connection_for(store_target) as worker:
        lock.execute("SELECT 1 FROM clearauth_cases WHERE case_id=%s FOR UPDATE", (first,))
        assert sweep_expired(worker, now, 10) == 0
    with connection_for(store_target) as worker:
        assert sweep_expired(worker, now - timedelta(microseconds=1), 10) == 0
        assert sweep_expired(worker, now, 10) == 1
        assert sweep_expired(worker, now, 10) == 0
        assert worker.execute("SELECT case_id FROM clearauth_cases").fetchall() == [(other,)]
        assert worker.execute(
            "SELECT case_id,reason,actor_id,request_id,erased_at FROM case_erasures"
        ).fetchone() == (first, "expiry", None, None, now)
