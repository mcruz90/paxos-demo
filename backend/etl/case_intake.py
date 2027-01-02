"""Prepare case documents at the deterministic text intake boundary."""

from dataclasses import dataclass, field, replace
from hashlib import sha256

from etl.denial_letter.document_type import classify
from etl.denial_letter.fields import DenialFields, extract_fields
from etl.text_rules import IntakeHeld, canonical_text
from security.case_tokens.combine import combine
from security.case_tokens.deidentify import MAX_INPUT
from security.case_tokens.fields import cued
from security.case_tokens.known_identity import KnownIdentity
from security.case_tokens.npi import OfflineRegistry
from security.case_tokens.tokens import TOKEN_LIKE, literals, rehydrate

MAX_DOCUMENT_CHARS = MAX_INPUT
MAX_DOCUMENT_BYTES = 4 * MAX_DOCUMENT_CHARS


@dataclass(frozen=True)
class CanonicalDocument:
    version_id: str
    kind: str
    body: str = field(repr=False)
    body_sha256: str


@dataclass(frozen=True)
class IntakeResult:
    document: CanonicalDocument
    tokenized_text: str = field(repr=False)
    denial: DenialFields | None = field(repr=False)


def _canonical_text(raw: bytes) -> str:
    return canonical_text(raw, MAX_DOCUMENT_CHARS)


@dataclass(frozen=True)
class CaseIntake:
    """One case's trusted identity and immutable token table snapshot."""

    identity: KnownIdentity = field(repr=False)
    _entries: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    _literals: frozenset[str] = field(default_factory=frozenset, repr=False)

    def ingest(
        self, data_origin: str, version_id: str, raw: bytes
    ) -> tuple[IntakeResult, "CaseIntake"]:
        """Return a document and the next table only after every intake check passes."""
        if data_origin != "synthetic":
            raise ValueError("synthetic_data_origin_required")
        body = _canonical_text(raw)
        prior = dict(self._entries)
        document_literals = literals((body,))
        if document_literals.intersection(prior):
            raise IntakeHeld("token_collision")

        # Intake uses the deterministic detector with an empty offline prescriber registry.
        reserved = self._literals | document_literals
        tokenized = combine(
            body,
            cued(body),
            [],
            OfflineRegistry(()),
            known=self.identity,
            mapping=prior,
            reserved=reserved,
        )
        if tokenized.residual is None or tokenized.residual.held:
            raise IntakeHeld("residual_identifier")

        kind = classify(body)
        denial = extract_fields(tokenized.text) if kind == "denial" else None
        document = CanonicalDocument(
            version_id, kind, body, sha256(body.encode("utf-8")).hexdigest()
        )
        snapshot = replace(self, _entries=tuple(tokenized.mapping.items()), _literals=reserved)
        return IntakeResult(document, tokenized.text, denial), snapshot

    def restore(self, text: str) -> str:
        """Restore only mapped tokens as a single operation on the trusted data plane."""
        mapping = dict(self._entries)
        remaining = TOKEN_LIKE.sub("", text)
        if "{{" in remaining or "}}" in remaining:
            raise IntakeHeld("unmapped_token")
        restored = rehydrate(text, mapping)
        if restored.unresolved:
            raise IntakeHeld("unmapped_token")
        return restored.text
