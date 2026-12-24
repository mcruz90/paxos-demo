# ADR 0028 — Accept CVE-2026-137940 in Pillow while ImageMath is banned

Status: Accepted (2026-12-23)

## Context

On 2026-12-23 pip-audit reported CVE-2026-137940 against Pillow 13.0.0, the
locked and newest release. The advisory lists no fixed version. An image in
mode `I` that holds `INT32_MIN` (a crafted TIFF can carry one) crashes the
process with SIGFPE when ImageMath divides it or takes its modulo by `-1`.
Opening or decoding the image does not trigger the bug.

The backend needs Pillow. `etl/document_file.py` uses it to check uploaded
JPEG, PNG and TIFF files, and `etl/denial_letter/pipeline.py` uses it to open
images for OCR. `pytesseract` depends on Pillow too. Replacing both with
PyMuPDF would mean rewriting the image checks and OCR for a bug that no
backend code can reach, and MuPDF is also a large C decoder.

At the time of this decision no first-party code uses ImageMath. Pillow
itself uses it only in its GIF save path (max, multiply, convert; no divide
or modulo). The backend never saves a Pillow image.

## Decision

Keep Pillow 13.0.0. Let pip-audit ignore only CVE-2026-137940, and keep the
bug unreachable with these guards:

1. **Lint ban.** Ruff rule TID251 bans `PIL.ImageMath` in every import and
   attribute form. The "Lint + type check" CI job fails on any use.
2. **Runtime check.** `tests/unit/test_pillow_imagemath_guard.py` runs both
   image paths on a TIFF that holds `INT32_MIN` and `-1`, in a fresh
   interpreter, and fails if `PIL.ImageMath` ends up in `sys.modules`. This
   catches indirect use by Pillow or another package.
3. **Format allowlist.** The OCR path opens only JPEG, PNG and TIFF, the same
   list as upload inspection. Other formats raise `ValueError`.
4. **Dated ignore.** The `--ignore-vuln` flag in `.github/workflows/ci.yml`
   carries this ADR's number and a review date.

## Consequences

- Remove the ignore, and then the ban if wanted, when Pillow publishes a
  fixed release. Upgrade through the normal dependency check. Review by
  2027-01-23 even if no fix has shipped.
- GIF and BMP files that `file_detector.detect` labels as images now fail
  in the OCR path with `ValueError`, which is the documented error of
  `process_denial_letter` for unsupported types.
- Any new need for ImageMath reopens this decision; do not suppress TID251.
