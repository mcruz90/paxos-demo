# ADR 0029 — Immutable page text for synthetic case documents

Accepted design on 2026-12-25. The OCR budgets remain provisional.

## Context

[ADR 0027](0027-synthetic-document-files.md) stores the original upload. OCR
can be expensive and rerunning a different engine can change evidence offsets.
The reader needs stable citations, explicit holds and the same access and
deletion guarantees as the source. The older denial-letter path stays separate.

## Decision

A session with a tenant and patient panel grant can request one synchronous
reading. The service checks the grant and synthetic case in a short transaction.
It returns an existing result or copies the verified source bytes. It releases
the transaction before starting extraction. A second transaction checks the
grant again, locks the case for update and checks for a winning insert before
writing. Revocation or erasure prevents the write. GET only looks up a result.

Migration 0011 stores a complete result keyed by tenant, case, document UUID
and reader version. A database identity allocated under the case lock orders
readings within that case, including holds. Numbers can have gaps. Each row
keeps the source SHA-256, actor and timestamp. Successful rows include canonical
text, its UTF-8 SHA-256, page references and OCR metadata. A hold keeps the
reason and page count and discards all text and references. No case event is
added. Changes to extraction or canonicalization require a new reader version.
Old rows remain immutable. Request erasure and retention delete all versions
before deleting files, under the current transaction's case tombstone.

### Extraction and safety

* UTF-8 input is a single page. PDF text follows file order. The reader drops
  the extractor's terminal LF and keeps internal line breaks. The 58 T-39
  text PDFs are compared exactly with their manifest lines joined by LF.
* A PDF image covering at least 25% of the page selects full-page OCR, ignoring
  any scanner text layer. Pages with ink but no text or with unknown glyphs
  also go to OCR. JPEG, PNG and individual TIFF frames use the same engine.
  Transparency is composited onto white. Blank pages keep zero-length ranges.
  Only an entirely empty document gets `no_text`. Ink without words gets
  `unreadable_page`.
* For text-layer pages, check the final annotated 100 dpi grayscale rendering.
  Invisible spans, word boxes under four pixels high or grayscale ranges under
  16 of 255 cause `hidden_text`. This admits white lettering on dark bands.
  Visible ink in a hidden word's box can mask the problem, especially when
  words overlap exactly. This check and the image threshold need evaluation
  on more layouts. The older white-fill check remains on its original path.
* Apply the shared text rules per page and again after joining with two LF
  characters. Also check instructions across page breaks with spaces in place
  of the breaks. Unsafe content holds as `unsafe_text`. A second pass that
  would change the canonical body holds as `unstable_text`.
* Upload still caps files at 10 MiB, cases at 50 MiB and PDFs at 100 pages.
  The reader limits each raster to 25 million pixels before rendering, about
  three letter pages at 300 dpi. Larger rasters get `page_too_large`.
  The joined body includes separators in its 1,000,000 code point limit
  (`text_too_large`). The separate intake limit remains 100,000.

### Worker boundaries

One reader slot per API process limits CPU use independently of upload
inspection. A fresh child receives bytes over stdin with a minimal runtime
environment. Its bounded JSON output is validated before persistence.
Parser diagnostics are discarded. The service logs fixed failure codes.
Windows jobs and POSIX process groups allow the outer timeout to terminate
OCR descendants too.

Tesseract reads English at 300 dpi with one OpenMP thread. Images and TSV
travel through pipes without temporary page files. Word confidences are
averaged per page and stored with the engine version. Confidence does not
decide holds. The Pillow allowlist and [ImageMath guard](0028-pillow-imagemath-accepted-risk.md)
cover this path. The synchronous budgets are 20 scans or TIFF frames
(`too_many_scanned_pages`), 15 seconds per OCR page including the version probe and 120 seconds total.
CI requires Tesseract via `REQUIRE_OCR_TESTS=1`. Measure the four synthetic
scans and a 20-page run for word errors, time and peak memory before finalizing
these limits. A missing engine, crash, invalid output, timeout or busy slot
returns 503 and leaves the request retryable. Only saturation sends Retry-After.

## Consequences

The body stays on the trusted data plane. It may contain identifiers. No model,
classification, token table, graph or evidence matching is involved. Checkboxes
can become stray characters and do not reliably encode selection. Handwriting
and languages other than English are unsupported. Multiple columns can mix
lines. Held documents still need a separate authorized original-file viewing
facility before a reviewer can resolve them.
