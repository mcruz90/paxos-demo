"""Tests for generic deterministic PA packet PDF renderer (T-39)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path

import fitz
import pytest

from etl.denial_letter import file_detector
from etl.denial_letter.file_detector import FileType
from golden_set import pa_packet_pdf as PP
from golden_set.markers import SYNTHETIC_MARKER
from security.sanitize import ocr_consistency_check

BACKEND_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = BACKEND_ROOT / "golden" / "synthetic" / "pa_packets" / "manifest.json"
HAND_LABELS = frozenset(
    {
        "approved",
        "denial_reasons",
        "primary_reason",
        "verdict",
        "ground_truth",
        "ground_truth_status",
        "expected_outcome",
        "confidence",
        "resolution_path",
        "appealable",
        "ready",
        "payer_outcome_if_submitted",
        "evidence_status",
    }
)
STATUS_TEXT_RE = re.compile(
    r"\b(not[_ ]documented|records[_ ]needed|exception[_ ]possible|not[_ ]met|insufficient|conflict)\b",
    re.I,
)
# NC-164: sha256 of clearauth-eval data/pa_packets/manifest.json (aa54eb9); the two copies must match byte for byte.
CLEARAUTH_MANIFEST_SHA256 = "fc26c9dc31b5ea8203656bb2cf9293496cc9f613865530f1f14acafbd3da6f3c"


def _status_scan_texts(obj: object) -> list[str]:
    """Every string, plus each list of plain strings (a page's lines) joined, so wrapped phrases are found."""
    if isinstance(obj, str):
        return [obj]
    children = list(obj.values()) if isinstance(obj, dict) else obj if isinstance(obj, list) else []
    texts = [t for c in children for t in _status_scan_texts(c)]
    if children and all(isinstance(c, str) for c in children):
        texts.append(" ".join(children))
    return texts


def _all_keys(obj: object) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _all_keys(v)}
    return {k for v in obj for k in _all_keys(v)} if isinstance(obj, list) else set()


def _all_strings(obj: object) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _all_strings(v)]
    return [s for v in obj for s in _all_strings(v)] if isinstance(obj, list) else []


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rendered_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out_dir = tmp_path_factory.mktemp("pa_packets_rendered")
    PP.render_manifest(MANIFEST_PATH, out_dir)
    return out_dir


def test_double_render_is_byte_identical(tmp_path: Path) -> None:
    out_a = tmp_path / "run_a"
    out_b = tmp_path / "run_b"
    PP.render_manifest(MANIFEST_PATH, out_a)
    PP.render_manifest(MANIFEST_PATH, out_b)

    files_a = sorted(p.relative_to(out_a) for p in out_a.rglob("*") if p.is_file())
    files_b = sorted(p.relative_to(out_b) for p in out_b.rglob("*") if p.is_file())
    assert files_a == files_b
    assert any(p.suffix == ".pdf" for p in files_a)
    for rel in files_a:
        assert (out_a / rel).read_bytes() == (out_b / rel).read_bytes(), str(rel)


def test_text_layer_round_trip_and_banner(rendered_dir: Path) -> None:
    manifest = _load_manifest()
    for pkt in manifest["packets"]:
        for doc_spec in pkt["docs"]:
            if doc_spec["render_mode"] != "text":
                continue
            pdf = fitz.open(rendered_dir / pkt["packet_id"] / doc_spec["filename"])
            assert len(pdf) == len(doc_spec["pages"])
            for page_idx, expected_lines in enumerate(doc_spec["pages"]):
                extracted = pdf[page_idx].get_text().splitlines()
                assert extracted == expected_lines, (
                    f"{pkt['packet_id']} {doc_spec['filename']} p{page_idx}"
                )
            full_text = "\n".join(pdf[i].get_text() for i in range(len(pdf)))
            assert SYNTHETIC_MARKER in full_text, doc_spec["filename"]
            pdf.close()

    with pytest.raises(ValueError, match="exceeds 80"):
        PP.render_text_pdf([["x" * 81]])
    with pytest.raises(ValueError, match="embedded newline"):
        PP.render_text_pdf([["a\nb"]])


def test_image_only_pages_have_no_text_layer_and_single_image(rendered_dir: Path) -> None:
    manifest = _load_manifest()
    image_docs = [
        (pkt["packet_id"], d)
        for pkt in manifest["packets"]
        for d in pkt["docs"]
        if d["render_mode"] == "image_only"
    ]
    assert len(image_docs) == 4
    for packet_id, doc_spec in image_docs:
        pdf = fitz.open(rendered_dir / packet_id / doc_spec["filename"])
        assert len(pdf) == len(doc_spec["pages"])
        for page_idx in range(len(pdf)):
            page = pdf[page_idx]
            assert page.get_text().strip() == ""
            assert len(page.get_images()) == 1
        pdf.close()


def test_etl_file_detector_and_ocr_consistency(rendered_dir: Path) -> None:
    manifest = _load_manifest()
    for pkt in manifest["packets"]:
        for doc_spec in pkt["docs"]:
            raw = (rendered_dir / pkt["packet_id"] / doc_spec["filename"]).read_bytes()
            assert file_detector.detect(raw) == FileType.pdf
            assert ocr_consistency_check(raw).has_hidden_content is False


def test_provenance_metadata_and_no_hand_labels(rendered_dir: Path) -> None:
    manifest = _load_manifest()
    assert _all_keys(manifest) & (HAND_LABELS | {"notes", "phi"}) == set()
    assert [s for s in _status_scan_texts(manifest) if STATUS_TEXT_RE.search(s)] == []
    assert manifest["data_origin"] == "synthetic"
    manifest_sha = hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest()
    assert manifest_sha == CLEARAUTH_MANIFEST_SHA256

    for pkt in manifest["packets"]:
        assert pkt["data_origin"] == "synthetic"
        pkt_json = json.loads(
            (rendered_dir / pkt["packet_id"] / "packet.json").read_text(encoding="utf-8")
        )
        assert pkt_json["data_origin"] == "synthetic"
        assert pkt_json["manifest_sha256"] == manifest_sha
        for doc_spec in pkt["docs"]:
            assert doc_spec["data_origin"] == "synthetic"
            fname = doc_spec["filename"].lower()
            assert "synthetic" not in fname and "origin" not in fname
            pdf = fitz.open(rendered_dir / pkt["packet_id"] / doc_spec["filename"])
            assert all(not v for k, v in pdf.metadata.items() if k != "format")
            pdf.close()


def test_cli_requires_out_flag(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        PP.main([])
    assert exc.value.code != 0

    out_dir = tmp_path / "rendered"
    assert PP.main(["--out", str(out_dir)]) == 0
    assert (out_dir / "PA-01" / "packet.json").is_file()
    assert not list((BACKEND_ROOT / "golden" / "synthetic" / "pa_packets").glob("*.pdf"))


def test_renderer_rejects_unsafe_paths_and_page_overflow(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        PP.render_text_pdf([["line"] * 60])

    for bad_pkt, bad_file in [
        ("../escape", "a.pdf"),
        ("a/b", "a.pdf"),
        ("PA-01", "../evil.pdf"),
        ("PA-01", "sub/a.pdf"),
    ]:
        bad_manifest = tmp_path / "bad_manifest.json"
        bad_manifest.write_text(
            json.dumps(
                {
                    "packets": [
                        {
                            "packet_id": bad_pkt,
                            "data_origin": "synthetic",
                            "docs": [
                                {
                                    "doc_id": "d1",
                                    "kind": "labs",
                                    "filename": bad_file,
                                    "render_mode": "text",
                                    "data_origin": "synthetic",
                                    "pages": [["SYNTHETIC — NO PHI"]],
                                }
                            ],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(ValueError):
            PP.render_manifest(bad_manifest, tmp_path / "out")


def test_real_pytesseract_ocr_on_image_only_page(rendered_dir: Path) -> None:
    if shutil.which("tesseract") is None:
        if os.environ.get("CI"):
            pytest.fail("tesseract binary missing in CI")
        pytest.skip("tesseract binary not on PATH")

    import io

    import pytesseract
    from PIL import Image

    manifest = _load_manifest()
    pkt = manifest["packets"][0]
    img_doc = next(d for d in pkt["docs"] if d["render_mode"] == "image_only")
    pdf = fitz.open(rendered_dir / pkt["packet_id"] / img_doc["filename"])
    pix = pdf[0].get_pixmap(matrix=fitz.Matrix(150 / 72, 150 / 72))
    text = pytesseract.image_to_string(Image.open(io.BytesIO(pix.tobytes("png"))))
    pdf.close()
    assert "SYNTHETIC" in text
    assert "E11.9" in text
    assert "8.2%" in text
