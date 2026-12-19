"""Generic deterministic PDF renderer for pre-paginated PA packet manifests (T-39).

Draws manifest lines verbatim without re-wrapping, adding, or dropping text, and
holds zero policy, status, or gold knowledge.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from golden_set.pdf import (
    _CHARS_PER_LINE,
    _FONT_SIZE,
    _LINE_HEIGHT,
    _MARGIN_X,
    _MARGIN_Y,
    _PAGE_HEIGHT,
    _PAGE_WIDTH,
)

DEFAULT_MANIFEST = (
    Path(__file__).resolve().parents[1] / "golden" / "synthetic" / "pa_packets" / "manifest.json"
)
_MAX_LINES_PER_PAGE = (_PAGE_HEIGHT - 2 * _MARGIN_Y) // _LINE_HEIGHT


def _validate_safe_name(value: str, label: str) -> None:
    if (
        not value
        or value in {".", ".."}
        or any(ch in value for ch in ("/", "\\", ":"))
        or Path(value).name != value
    ):
        raise ValueError(f"unsafe {label}: {value!r}")


def _validate_pages(pages: list[list[str]]) -> None:
    if not pages:
        raise ValueError("document must contain at least one page")
    for page_idx, lines in enumerate(pages):
        if len(lines) > _MAX_LINES_PER_PAGE:
            raise ValueError(f"page {page_idx} exceeds {_MAX_LINES_PER_PAGE} lines ({len(lines)})")
        for line_idx, line in enumerate(lines):
            if "\n" in line or "\r" in line:
                raise ValueError(f"page {page_idx} line {line_idx} contains embedded newline")
            if len(line) > _CHARS_PER_LINE:
                raise ValueError(
                    f"page {page_idx} line {line_idx} exceeds {_CHARS_PER_LINE} chars ({len(line)})"
                )


def render_text_pdf(pages: list[list[str]]) -> bytes:
    """Render pre-wrapped pages into a deterministic text-layer PDF."""
    import fitz

    _validate_pages(pages)
    doc = fitz.open()
    font = fitz.Font("helv")
    for lines in pages:
        page = doc.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
        writer = fitz.TextWriter(page.rect)
        y = float(_MARGIN_Y)
        for line in lines:
            writer.append((float(_MARGIN_X), y), line, font=font, fontsize=_FONT_SIZE)
            y += _LINE_HEIGHT
        writer.write_text(page)
    doc.set_metadata({})
    raw = doc.tobytes(no_new_id=True, garbage=4, deflate=True)
    doc.close()
    return raw


def render_image_only_pdf(pages: list[list[str]], dpi: int = 150) -> bytes:
    """Render pre-wrapped pages into a deterministic rasterized image-only PDF."""
    import fitz

    src_bytes = render_text_pdf(pages)
    src = fitz.open(stream=src_bytes, filetype="pdf")
    out = fitz.open()
    matrix = fitz.Matrix(dpi / 72, dpi / 72)
    for idx in range(len(src)):
        pix = src[idx].get_pixmap(matrix=matrix)
        page = out.new_page(width=_PAGE_WIDTH, height=_PAGE_HEIGHT)
        page.insert_image(page.rect, stream=pix.tobytes("png"))
    src.close()
    out.set_metadata({})
    raw = out.tobytes(no_new_id=True, garbage=4, deflate=True)
    out.close()
    return raw


def render_document(doc_spec: dict[str, Any]) -> bytes:
    """Render one manifest document dict according to its render_mode."""
    mode = doc_spec["render_mode"]
    pages = doc_spec["pages"]
    if mode == "text":
        return render_text_pdf(pages)
    if mode == "image_only":
        return render_image_only_pdf(pages)
    raise ValueError(f"unsupported render_mode: {mode!r}")


def render_manifest(manifest_path: Path, out_dir: Path) -> list[Path]:
    """Render every packet in *manifest_path* into *out_dir* and write packet.json."""
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    written: list[Path] = []

    for pkt in manifest["packets"]:
        _validate_safe_name(pkt["packet_id"], "packet_id")
        pkt_dir = out_dir / pkt["packet_id"]
        pkt_dir.mkdir(parents=True, exist_ok=True)
        doc_records = []
        for doc_spec in pkt["docs"]:
            _validate_safe_name(doc_spec["filename"], "filename")
            pdf_bytes = render_document(doc_spec)
            pdf_path = pkt_dir / doc_spec["filename"]
            pdf_path.write_bytes(pdf_bytes)
            written.append(pdf_path)
            doc_records.append(
                {
                    "doc_id": doc_spec["doc_id"],
                    "kind": doc_spec["kind"],
                    "filename": doc_spec["filename"],
                    "render_mode": doc_spec["render_mode"],
                    "data_origin": doc_spec["data_origin"],
                    "sha256": hashlib.sha256(pdf_bytes).hexdigest(),
                }
            )
        pkt_meta = {
            "packet_id": pkt["packet_id"],
            "data_origin": pkt["data_origin"],
            "manifest_sha256": manifest_sha,
            "docs": doc_records,
        }
        meta_path = pkt_dir / "packet.json"
        meta_path.write_text(json.dumps(pkt_meta, indent=2) + "\n", encoding="utf-8")
        written.append(meta_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render PA packet PDFs from manifest.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out", type=Path, required=True, help="Required output directory")
    args = parser.parse_args(argv)
    render_manifest(args.manifest, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
