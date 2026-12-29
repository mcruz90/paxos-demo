"""Validated reader output and separate summary and text responses."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ReadMethod = Literal["text", "pdf_text", "ocr"]
HoldCode = Literal[
    "no_text",
    "hidden_text",
    "unsafe_text",
    "unstable_text",
    "unreadable_page",
    "too_many_scanned_pages",
    "page_too_large",
    "text_too_large",
]


class ReadingPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    number: int = Field(ge=1, le=100)
    method: ReadMethod
    start: int = Field(ge=0, le=1_000_000)
    end: int = Field(ge=0, le=1_000_000)
    mean_confidence: float | None = Field(default=None, ge=0, le=100)


class ReadingResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    status: Literal["read", "held"]
    hold_code: HoldCode | None = None
    page_count: int = Field(ge=0, le=100)
    pages: list[ReadingPage] = Field(default_factory=list, max_length=100)
    text: str | None = Field(default=None, max_length=1_000_000, repr=False)
    ocr_version: str | None = Field(default=None, pattern=r"^[0-9][0-9a-zA-Z.+_-]{0,63}$")


class StoredReading(ReadingResult):
    reading_number: int = Field(ge=1)
    reader_version: int = Field(ge=1)
    methods: list[ReadMethod]


class ReadingSummary(BaseModel):
    status: Literal["read", "held"]
    hold_code: HoldCode | None
    page_count: int
    methods: list[ReadMethod]
    reading_number: int
    reader_version: int


class ReadingNotFound(BaseModel):
    detail: Literal["case_not_found", "document_not_found", "document_not_read"]


class InvalidReadingRequest(BaseModel):
    detail: Literal["invalid_reading_request"]


class ReadingFailure(BaseModel):
    code: Literal["document_reading_busy", "document_read_timeout", "document_read_unavailable"]


class ReadingUnavailable(BaseModel):
    detail: ReadingFailure | Literal["case_service_unavailable"]
