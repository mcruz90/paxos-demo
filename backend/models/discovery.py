"""Wire contracts for fixed discovery snapshots and case-local attachment commands."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from models.case_evidence import Digest, ExcerptSpan, FrozenRecord, RecordId
from models.case_store import PersistentCaseId


class DiscoveryWrite(FrozenRecord):
    expected_revision: int = Field(ge=1, le=2**63 - 1)


class DiscoverySearch(DiscoveryWrite):
    request_id: RecordId | None = None
    query: str = Field(max_length=256)


class AttachmentRequest(DiscoveryWrite):
    request_id: RecordId


EvidenceRole = Literal["patient_evidence", "context_only"]
SourceCategory = Literal["clinical_note", "document_index", "guideline", "research", "drug_label"]


class InvalidEvidenceRole(ValueError):
    pass


def attachment_role(category: SourceCategory, requested: EvidenceRole | None) -> EvidenceRole:
    if category in ("guideline", "research", "drug_label"):
        if requested == "patient_evidence":
            raise InvalidEvidenceRole("Literature and drug labels may only be attached as context.")
        return "context_only"
    return requested or "patient_evidence"


class AttachResult(AttachmentRequest):
    result_id: PersistentCaseId
    role: EvidenceRole = Field(
        default_factory=lambda: "patient_evidence",
        description="If omitted, literature defaults to context_only and other sources to patient_evidence.",
    )

    @property
    def requested_role(self) -> EvidenceRole | None:
        return self.role if "role" in self.model_fields_set else None


class SourceIdentity(FrozenRecord):
    source_id: RecordId
    source_version_id: RecordId
    category: SourceCategory
    title: str = Field(min_length=1, max_length=200)
    content_sha256: Digest


class FullTextSource(SourceIdentity, ExcerptSpan):
    availability: Literal["full_text"] = "full_text"


class MetadataSource(SourceIdentity):
    availability: Literal["metadata_only"] = "metadata_only"
    start: None = None
    end: None = None
    excerpt: None = None


class FullTextResult(FullTextSource):
    result_id: PersistentCaseId


class MetadataResult(MetadataSource):
    result_id: PersistentCaseId


DiscoveryItem = Annotated[FullTextResult | MetadataResult, Field(discriminator="availability")]


class DiscoveryResults(FrozenRecord):
    query_id: PersistentCaseId
    query: str = Field(max_length=256)
    revision: int
    items: tuple[DiscoveryItem, ...]


class CaseAttachment(FrozenRecord):
    attachment_id: PersistentCaseId
    item: DiscoveryItem
    actor_id: RecordId
    attached_at: AwareDatetime
    role: EvidenceRole


class DiscoveryQuerySummary(FrozenRecord):
    query_id: PersistentCaseId
    query: str
    revision: int
    created_at: AwareDatetime | None
    item_count: int


class DiscoveryNotFound(FrozenRecord):
    detail: Literal["case_not_found"]


class DiscoveryUnavailable(FrozenRecord):
    detail: Literal["case_service_unavailable"]


class DiscoveryConflict(FrozenRecord):
    detail: Literal["case_conflict"]
    code: Literal["stale_case_revision", "idempotency_conflict"]
