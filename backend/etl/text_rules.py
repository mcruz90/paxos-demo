"""Canonical UTF-8 text for stable document citations and deterministic intake."""

import re

from etl.denial_letter.file_detector import FileType, detect
from security.sanitize import sanitize_extracted_text

_UNSUPPORTED_CONTROL = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class IntakeHeld(ValueError):
    """Intake or restoration stopped with a reason that can be logged."""


def canonical_text(raw: bytes, limit: int) -> str:
    if len(raw) > 4 * limit:
        raise IntakeHeld("document_too_large")
    try:
        if detect(raw) != FileType.text:
            raise ValueError
        text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except ValueError:
        raise IntakeHeld("unsupported_document") from None
    if len(text) > limit:
        raise IntakeHeld("document_too_large")
    if _UNSUPPORTED_CONTROL.search(text):
        raise IntakeHeld("unsupported_document")
    sanitized = sanitize_extracted_text(text)
    if sanitized.suspicious:
        raise IntakeHeld("unsafe_document")
    if len(sanitized.clean_text) > limit:
        raise IntakeHeld("document_too_large")
    if not sanitized.clean_text.strip():
        raise IntakeHeld("empty_document")
    return sanitized.clean_text
