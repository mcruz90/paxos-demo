"""Case transaction orchestration: authorize, perform I/O, commit, then return."""

from collections.abc import Iterator
from contextlib import contextmanager

from audit.store import AuditStore
from cases.store_rules import DEFAULT_CASE_LIST_LIMIT, CaseListCursor
from models.schemas import (
    CaseAccess,
    CaseCreateRequest,
    CaseEventRecord,
    CaseIdentity,
    CaseListResponse,
    CaseRecord,
)
from storage.case_authorization import CaseAccessDenied, resolve_case_access
from storage.case_erasure import erase_case
from storage.case_repository import CaseRepository
from storage.config import DatabaseConfig
from storage.connection import checked_connection
from storage.discovery import DiscoveryStore


class CaseService:
    def __init__(self, config: DatabaseConfig, identity: CaseIdentity, audit_store: AuditStore):
        self.config = config
        self.identity = identity
        self.audit_store = audit_store

    @contextmanager
    def authorized_case(self, patient_ref: str) -> Iterator[tuple[CaseRepository, CaseAccess]]:
        with checked_connection(self.config) as conn:
            grant = resolve_case_access(conn, self.identity, patient_ref)
            yield CaseRepository(conn), grant

    def create(self, patient_ref: str, command: CaseCreateRequest) -> CaseRecord:
        with self.authorized_case(patient_ref) as (repo, grant):
            result = repo.create_case(grant, command)
        # The connection context has committed successfully before this return.
        return result

    def erase(self, patient_ref, case_id, request_id):
        with checked_connection(self.config) as conn:
            receipt = erase_case(conn, self.identity, patient_ref, case_id, request_id)
        self.audit_store.purge_case_records(self.identity.tenant_id, case_id)
        return receipt

    def read(self, patient_ref: str, case_id: str) -> CaseRecord:
        with self.authorized_case(patient_ref) as (repo, grant):
            result = repo.read_case(grant, case_id)
            if result is None:
                raise CaseAccessDenied()
        return result

    def events(self, patient_ref: str, case_id: str) -> tuple[CaseEventRecord, ...]:
        with self.authorized_case(patient_ref) as (repo, grant):
            if repo.read_case(grant, case_id) is None:
                raise CaseAccessDenied()
            result = repo.events_for_case(grant, case_id)
        return result

    def list_cases(
        self,
        *,
        limit: int = DEFAULT_CASE_LIST_LIMIT,
        cursor: CaseListCursor | None = None,
    ) -> CaseListResponse:
        with checked_connection(self.config) as conn:
            return CaseRepository(conn).list_cases(self.identity, limit=limit, cursor=cursor)

    @contextmanager
    def discovery(
        self, patient_ref: str, case_id: str, *, write: bool = False
    ) -> Iterator[DiscoveryStore]:
        with self.authorized_case(patient_ref) as (repo, grant):
            yield DiscoveryStore(repo.connection, grant, case_id, write)
