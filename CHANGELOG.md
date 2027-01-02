# Changelog

## Unreleased

T-41 adds session-only POST and GET reading routes for stored synthetic documents. POST returns a summary. GET returns stable page offsets and text for successful readings. A held document carries a reason. Erasure and retention remove all readings. Apply migration 0011 and provide local English Tesseract for scanned pages. See ADR 0029.

CI accepts one Pillow advisory, CVE-2026-137940, which has no fixed release (ADR 0028). The bug needs Pillow's ImageMath module, so ruff now bans `PIL.ImageMath`, and a test fails if the image paths load it. Denial-letter OCR now opens only JPEG, PNG and TIFF; a GIF or BMP letter fails with `ValueError` ("unsupported image format").

The Groq provider is removed (T-52). `LLM_BACKEND=groq` is rejected with the same "Unknown LLM_BACKEND" error as any unknown provider, when an appeal request builds the backend. If your `.env` sets `LLM_BACKEND=groq`, set `LLM_BACKEND=mock` instead.

Case creation and text ingest now require an explicit synthetic origin. Tenant admins can erase a case and its stored history. The retention CLI expires synthetic cases after the tenant's configured period, with a 30-day default. ADR 0026 describes process-local audit retention.

Patient-scoped file intake now accepts synthetic documents with retry-safe IDs. A new file records a document_uploaded event. Reusing its ID with a changed filename returns 409. PDF and image inspection returns 503 when busy, when it times out (previously 422), or when the worker fails. Explicit erasure and retention expiry remove the files with their case. See ADR 0027.

### Documentation
- ADR 0005 amended (2026-12-28, accepted by May): feature branches target `main`, `demo` syncs from `main` only on May's explicit presentation sync, and `demo` never makes live model calls by default. `README.md`, `docs/architecture/01-system-overview.md`, and `docs/architecture/adr/README.md` updated accordingly (NC-404).
- `docs/architecture/09-test-architecture.md` test-module counts updated to match `main` (`760045f`): 87 backend unit, 34 backend integration, 1 backend contract, 61 frontend Vitest, and 11 Playwright E2E spec files (NC-627).
