"""T-36 lock-order reproducers R1 and R2 (docs/architecture/plans/PLAN-T36-0008-amend.md, register row NC-90).

Owner: Claude. Codex must not edit this file; send change requests to the coordinator.

Both tests are expected RED on the code before T-36, which locks the case row
``WHERE tenant_id AND case_id`` FOR UPDATE before the panel grant lookup. Both
must be GREEN after plan step 2: grant locks first, then the case row locked
``WHERE tenant_id AND patient_ref AND case_id``.

R1: three actor connections (discovery, review, multi-row revoker) and one
observer connection that waits on ``pg_blocking_pids`` instead of sleeping.
Under the old order the waits form the cycle discovery -> review (case row) ->
revoker (m1) -> discovery (m2), and PostgreSQL aborts one transaction with
DeadlockDetected. Under grant-first order there is no cycle: discovery commits,
the revoker commits, and review gets case_not_found.

R2: a caller with a PAT-X grant names PAT-Y's case. The result must be
case_not_found, and at the end of each connection the review service used, a
second connection must get PAT-Y's row with FOR UPDATE NOWAIT.

Runner: PostgreSQL 18 and an explicit TEST_DATABASE_URL, as for the other
``postgres`` tests; without it every test here skips. Each test runs in its own
UUID schema, which the ``isolated_database`` fixture drops. All tenants,
patients, principals, groups and grants here are synthetic.
"""

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from uuid import UUID

import psycopg
import pytest
from psycopg.errors import DeadlockDetected, InsufficientPrivilege, LockNotAvailable

from models.requests import AppealRequest
from models.schemas import CaseAccess, CaseCreateRequest, CaseIdentity
from storage.appeal_review_service import ReviewService
from storage.case_authorization import CaseAccessDenied, resolve_case_access
from storage.case_repository import CaseRepository
from storage.discovery import DiscoveryStore
from tests.integration.test_case_repository import store_target as store_target
from tests.integration.test_postgres_foundation import connection_for
from tests.integration.test_postgres_foundation import isolated_database as isolated_database
from tests.integration.test_resume import _exception_request

pytestmark = pytest.mark.postgres
TENANT = "tenant-t36"
WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0
DELETE_MEMBER = (
    "DELETE FROM clearauth_panel_members WHERE tenant_id=%s AND group_id=%s AND actor_id=%s"
)
Target = tuple[object, str]


def seed_member(conn: psycopg.Connection, subject: str, actor: str, group: str, patient: str):
    conn.execute(
        "INSERT INTO clearauth_case_principals (tenant_id,subject_id,actor_id,role,active) "
        "VALUES (%s,%s,%s,'coordinator',true)",
        (TENANT, subject, actor),
    )
    conn.execute("INSERT INTO clearauth_panel_groups VALUES (%s,%s)", (TENANT, group))
    conn.execute("INSERT INTO clearauth_panel_members VALUES (%s,%s,%s)", (TENANT, group, actor))
    conn.execute("INSERT INTO clearauth_panel_patients VALUES (%s,%s,%s)", (TENANT, group, patient))


def create_case(conn: psycopg.Connection, actor: str, patient: str, key: str) -> str:
    grant = CaseAccess(tenant_id=TENANT, actor_id=actor, patient_ref=patient)
    command = CaseCreateRequest(data_origin="synthetic", idempotency_key=key)
    return CaseRepository(conn).create_case(grant, command).case_id


def request_for(case_id: str, patient: str) -> AppealRequest:
    return _exception_request("t36-lock-repro").model_copy(
        update={"tenant_id": TENANT, "patient_ref": patient, "case_id": UUID(case_id)}
    )


def identity(subject: str) -> CaseIdentity:
    return CaseIdentity(tenant_id=TENANT, subject_id=subject)


@contextmanager
def tuned(target: Target) -> Iterator[psycopg.Connection]:
    """Short lock waits so no test can hang; deadlock detection fires first."""
    with connection_for(target) as conn:
        conn.execute("SET LOCAL lock_timeout = '4s'")
        try:
            with conn.transaction():
                conn.execute("SET LOCAL deadlock_timeout = '200ms'")
        except InsufficientPrivilege:
            pass  # The server default (1s) still fires well before lock_timeout.
        yield conn


class Recorder:
    """Connection factory for ReviewService that exposes the backend pid.

    ``on_close`` runs at the end of each connection's use, before its commit or
    rollback, so every lock the service took is still held at that moment.
    """

    def __init__(self, target: Target, on_close: Callable[[], None] | None = None):
        self.target = target
        self.on_close = on_close
        self.pid: int | None = None

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        with tuned(self.target) as conn:
            self.pid = conn.info.backend_pid
            try:
                yield conn
            finally:
                if self.on_close is not None:
                    self.on_close()


def deadlocked(outcome: object) -> bool:
    """True if a DeadlockDetected is anywhere in the cause/context chain."""
    seen: set[int] = set()
    error = outcome if isinstance(outcome, BaseException) else None
    while error is not None and id(error) not in seen:
        if isinstance(error, DeadlockDetected):
            return True
        seen.add(id(error))
        error = error.__cause__ or error.__context__
    return False


def start(name: str, work: Callable[[], object], outcomes: dict[str, object]) -> threading.Thread:
    def body() -> None:
        try:
            outcomes[name] = work()
        except BaseException as error:  # Recorded and asserted by the test.
            outcomes[name] = error

    thread = threading.Thread(target=body, name=name, daemon=True)
    thread.start()
    return thread


def wait_until_blocked(target: Target, pid: Callable[[], int | None], thread: threading.Thread):
    """Return once the thread's backend waits on a lock, or the thread has ended."""
    deadline = time.monotonic() + WAIT_SECONDS
    with connection_for(target) as observer:
        while time.monotonic() < deadline:
            current = pid()
            if not thread.is_alive():
                return
            if current is not None:
                row = observer.execute(
                    "SELECT cardinality(pg_blocking_pids(%s))", (current,)
                ).fetchone()
                if row is not None and row[0] > 0:
                    return
            time.sleep(0.02)
    raise AssertionError(f"{thread.name} never waited on a lock")


def row_lock_state(target: Target, case_id: str) -> str:
    with connection_for(target) as conn:
        try:
            with conn.transaction():
                conn.execute(
                    "SELECT 1 FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s "
                    "FOR UPDATE NOWAIT",
                    (TENANT, case_id),
                )
        except LockNotAvailable:
            return "locked"
    return "free"


@pytest.fixture
def r1_case(store_target):
    with connection_for(store_target) as conn:
        seed_member(conn, "review@example.test", "staff-a", "group-1", "PAT-X")
        seed_member(conn, "discovery@example.test", "staff-b", "group-2", "PAT-X")
        case_id = create_case(conn, "staff-a", "PAT-X", "t36-r1")
    return store_target, case_id


def discovery_actor(target, case_id, barrier, lock_case, pids) -> str:
    """Discovery write path: grant (FOR SHARE on m2) first, then the case row."""
    with tuned(target) as conn:
        pids["discovery"] = conn.info.backend_pid
        grant = resolve_case_access(conn, identity("discovery@example.test"), "PAT-X")
        barrier.wait(WAIT_SECONDS)
        if not lock_case.wait(WAIT_SECONDS):
            raise TimeoutError("lock_case never signalled")
        store = DiscoveryStore(conn, grant, case_id, write=True)
        assert store.case.patient_ref == "PAT-X"
    return "committed"


def revoker_actor(target, barrier, revoke_m2, pids) -> str:
    """One transaction that revokes m1, then m2 (held FOR SHARE by discovery)."""
    with tuned(target) as conn:
        pids["revoker"] = conn.info.backend_pid
        conn.execute(DELETE_MEMBER, (TENANT, "group-1", "staff-a"))
        barrier.wait(WAIT_SECONDS)
        if not revoke_m2.wait(WAIT_SECONDS):
            raise TimeoutError("revoke_m2 never signalled")
        conn.execute(DELETE_MEMBER, (TENANT, "group-2", "staff-b"))
    return "committed"


def run_r1(target: Target, case_id: str) -> dict[str, object]:
    outcomes: dict[str, object] = {}
    pids: dict[str, int] = {}
    barrier, revoke_m2, lock_case = threading.Barrier(3), threading.Event(), threading.Event()
    recorder = Recorder(target)
    service = ReviewService(recorder.connect, identity("review@example.test"))
    threads = [
        start(
            "discovery",
            lambda: discovery_actor(target, case_id, barrier, lock_case, pids),
            outcomes,
        ),
        start("revoker", lambda: revoker_actor(target, barrier, revoke_m2, pids), outcomes),
    ]
    try:
        barrier.wait(WAIT_SECONDS)  # discovery holds m2 FOR SHARE; revoker deleted m1.
        review = start("review", lambda: service.bind(request_for(case_id, "PAT-X")), outcomes)
        threads.append(review)
        # Old order: review holds the case row and waits for m1. New order: it waits for m1.
        wait_until_blocked(target, lambda: recorder.pid, review)
        revoke_m2.set()
        wait_until_blocked(target, lambda: pids.get("revoker"), threads[1])
        lock_case.set()  # Old order: discovery now waits for the case row -> cycle.
    finally:
        barrier.abort()  # Releases any actor still waiting; no effect on those past it.
        revoke_m2.set()
        lock_case.set()
        for thread in threads:
            thread.join(JOIN_SECONDS)
    assert not [t.name for t in threads if t.is_alive()], "a connection thread hung"
    return outcomes


def test_r1_grant_first_order_has_no_deadlock_with_multi_row_revoker(r1_case):
    target, case_id = r1_case
    outcomes = run_r1(target, case_id)
    aborted = sorted(name for name, outcome in outcomes.items() if deadlocked(outcome))
    assert aborted == [], f"DeadlockDetected aborted {aborted}: case locked before grant"
    assert outcomes["discovery"] == "committed", outcomes["discovery"]
    assert outcomes["revoker"] == "committed", outcomes["revoker"]
    review = outcomes["review"]
    assert isinstance(review, CaseAccessDenied), review
    assert str(review) == "case_not_found"
    with connection_for(target) as conn:
        assert conn.execute(
            "SELECT count(*) FROM clearauth_panel_members WHERE tenant_id=%s", (TENANT,)
        ).fetchone() == (0,)
        with pytest.raises(CaseAccessDenied):
            resolve_case_access(conn, identity("review@example.test"), "PAT-X")


@pytest.fixture
def r2_case(store_target):
    with connection_for(store_target) as conn:
        seed_member(conn, "x@example.test", "staff-x", "group-x", "PAT-X")
        seed_member(conn, "y@example.test", "staff-y", "group-y", "PAT-Y")
        create_case(conn, "staff-x", "PAT-X", "t36-r2-x")
        foreign = create_case(conn, "staff-y", "PAT-Y", "t36-r2-y")
    return store_target, foreign


def test_r2_probe_detects_a_held_row_lock(r2_case):
    """Control: the NOWAIT probe reports a lock that another connection holds."""
    target, foreign = r2_case
    with connection_for(target) as holder:
        holder.execute(
            "SELECT 1 FROM clearauth_cases WHERE tenant_id=%s AND case_id=%s FOR UPDATE",
            (TENANT, foreign),
        )
        assert row_lock_state(target, foreign) == "locked"
    assert row_lock_state(target, foreign) == "free"


@pytest.mark.parametrize("named_patient", ["PAT-X", "PAT-Y"])
def test_r2_pat_x_grant_never_locks_pat_y_case(r2_case, named_patient):
    target, foreign = r2_case
    probes: list[str] = []
    recorder = Recorder(target, on_close=lambda: probes.append(row_lock_state(target, foreign)))
    service = ReviewService(recorder.connect, identity("x@example.test"))
    with pytest.raises(CaseAccessDenied) as denied:
        service.bind(request_for(foreign, named_patient))
    assert str(denied.value) == "case_not_found"
    assert probes, "the review service opened no connection"
    assert probes == ["free"] * len(probes), f"PAT-Y case row was locked: {probes}"
