"""Thread-safe, process-local audit records for one application instance."""

from threading import Lock

from models.schemas import AuditRecord
from security.tenancy import TenancyScope, record_in_scope


class AuditWriteError(RuntimeError):
    """Storage adapters wrap driver write failures in this exception."""


class AuditStore:
    def __init__(self) -> None:
        self._records: list[AuditRecord] = []
        self._keys: set[str] = set()
        self._lock = Lock()

    def write(self, record: AuditRecord) -> bool:
        with self._lock:
            if record.idempotency_key in self._keys:
                return False
            self._keys.add(record.idempotency_key)
            self._records.append(record)
            return True

    def all_records(self, scope: TenancyScope) -> list[AuditRecord]:
        with self._lock:
            return [r for r in self._records if record_in_scope(r.tenant_id, scope)]

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._keys.clear()

    def purge_case_records(self, tenant_id: str, case_id: str) -> None:
        with self._lock:
            prefix = case_id + ":a"
            self._records = [
                record
                for record in self._records
                if record.tenant_id != tenant_id or not record.correlation_id.startswith(prefix)
            ]
            self._keys = {record.idempotency_key for record in self._records}
