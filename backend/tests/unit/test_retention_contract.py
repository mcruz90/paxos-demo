import json
from pathlib import Path


def test_published_case_erasure_contract():
    root = Path(__file__).parents[3]
    spec = json.loads((root / "openapi.json").read_text())
    path = "/api/patients/{patient_ref}/cases/{case_id}/erasure"
    responses = spec["paths"][path]["post"]["responses"]
    for status, detail in (("404", "case_not_found"), ("409", "case_conflict")):
        ref = responses[status]["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
        model = spec["components"]["schemas"][ref]
        assert model["properties"]["detail"]["const"] == detail
    assert "data_origin" in spec["components"]["schemas"]["CaseCreateRequest"]["required"]
    assert path in (root / "src/generated/api-types.d.ts").read_text()
