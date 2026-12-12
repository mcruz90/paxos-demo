import json
from pathlib import Path


def test_published_case_erasure_contract():
    root = Path(__file__).parents[3]
    spec = json.loads((root / "openapi.json").read_text())
    path = "/api/patients/{patient_ref}/cases/{case_id}/erasure"
    assert "post" in spec["paths"][path]
    assert "data_origin" in spec["components"]["schemas"]["CaseCreateRequest"]["required"]
    assert path in (root / "src/generated/api-types.d.ts").read_text()
