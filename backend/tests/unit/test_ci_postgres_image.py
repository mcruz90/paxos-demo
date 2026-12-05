"""The integration CI service must run the same pinned image as the local database."""

import re
from pathlib import Path


def _image(path: Path) -> str:
    images = [
        line.strip().removeprefix("image:").strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.lstrip().startswith("image:")
    ]
    assert len(images) == 1, f"{path.name}: expected one image, found {len(images)}"
    return images[0]


def test_ci_postgres_image_matches_compose():
    root = Path(__file__).resolve().parents[3]
    image = _image(root / "compose.integration-db.yaml")
    assert _image(root / ".github/workflows/ci.yml") == image
    assert re.fullmatch(r"postgres:[^@\s]+@sha256:[0-9a-fA-F]{64}", image), image
