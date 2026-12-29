"""Sanitize each page, then verify that the joined text is stable for citations."""

from dataclasses import dataclass, field

from etl.text_rules import IntakeHeld, canonical_text
from models.document_reading import HoldCode, ReadingPage, ReadingResult, ReadMethod
from security.sanitize import sanitize_extracted_text

TEXT_LIMIT = 1_000_000


class Hold(Exception):
    def __init__(self, code: HoldCode):
        self.code = code
        super().__init__(code)


@dataclass
class Pages:
    count: int = 0
    scans: int = 0
    version: str | None = None
    _parts: list[str] = field(default_factory=list, repr=False)
    _refs: list[ReadingPage] = field(default_factory=list)

    def add(self, raw: bytes, method: ReadMethod, confidence: float | None = None) -> None:
        try:
            text = canonical_text(raw, TEXT_LIMIT)
        except IntakeHeld as exc:
            if str(exc) == "empty_document":
                text = ""
            elif str(exc) == "document_too_large":
                raise Hold("text_too_large") from None
            else:
                raise Hold("unsafe_text") from None
        start = self._refs[-1].end + 2 if self._refs else 0
        end = start + len(text)
        if end > TEXT_LIMIT:
            raise Hold("text_too_large")
        self._parts.append(text)
        self._refs.append(
            ReadingPage(
                number=len(self._parts),
                method=method,
                start=start,
                end=end,
                mean_confidence=confidence,
            )
        )

    def finish(self) -> ReadingResult:
        text = "\n\n".join(self._parts)
        if not text.strip():
            raise Hold("no_text")
        try:
            again = canonical_text(text.encode(), TEXT_LIMIT)
        except IntakeHeld as exc:
            if str(exc) == "unsafe_document":
                raise Hold("unsafe_text") from None
            raise Hold("unstable_text") from None
        if again != text:
            raise Hold("unstable_text")
        if len(self._parts) > 1 and sanitize_extracted_text(" ".join(self._parts)).suspicious:
            raise Hold("unsafe_text")
        return ReadingResult(
            status="read",
            text=text,
            pages=self._refs,
            page_count=self.count,
            ocr_version=self.version,
        )
