"""Conservative chart evidence for the explicitly bound PSM013 initial RA pathway."""

import re
from datetime import date, datetime

from dateutil.parser import parse
from dateutil.relativedelta import relativedelta

from agents.requirements_lookup import InitialRaBinding
from cases.assessment_evidence import Evidence, assessment, finding, matching, supporting
from cases.assessment_records import Assessment, Finding
from models.case_evidence import CaseRecord

DIGEST = "9e331ae8972121984ae71664749dda147d27028b4085f90bb6ed3b744d2e214e"
PREFERRED = r"(?:cyltezo|simlandi|adalimumab-(?:aaty|adbm|ryvk))"
THERAPY = r"(?:methotrexate|leflunomide|hydroxychloroquine|sulfasalazine|etanercept|abatacept)"
MONTH = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
DAY = rf"(?:{MONTH} \d{{1,2}}(?:,? \d{{4}})?|\d{{1,2}}/\d{{1,2}}(?:/\d{{4}})?)"
PERIOD = rf"(?P<start>{DAY})\s*(?:through|to|[–-])\s*(?P<end>{DAY})"
DMARD = re.compile(
    rf"(?:stiffness and swelling persisted on |treated with )?(?:weekly )?{THERAPY}"
    rf"(?: weekly)? (?:from )?{PERIOD}(?: with persistent swelling| for rheumatoid arthritis)?\.?"
)
TRIAL = re.compile(
    rf"{PERIOD}\s*\|\s*(?P<drug>{PREFERRED}) administered\s*\|\s*stopped after (?:recurrent )?(?:generalized hives|anaphylaxis|rash)\.?"
)
TRIAL_NARRATIVE = re.compile(
    rf"(?P<drug>{PREFERRED}) (?:administered |given )?(?:from )?{PERIOD}[:;,] "
    r"(?:stopped|discontinued) (?:after|due to) (?:recurrent )?(?:generalized hives|anaphylaxis|rash)\.?"
)
REACTION = re.compile(
    rf"(?:i reviewed the previous reaction and formulation differences\. )?(?:in my judgment, |i attest that )"
    rf"continuing (?P<drug>{PREFERRED}) would cause (?:a significant allergy|a serious adverse reaction) "
    r"because of an inactive ingredient (?:difference|that differs in the requested formulation)\.?"
)


# Reconcile additional statements about the material criteria before release.
MATERIAL = re.compile(
    rf"\b(?:{PREFERRED}|{THERAPY}|humira|biologic|allerg\w*|inactive ingredient|rheumatologist|"
    r"consultation|trial|ndc|contraindicat\w*|concurrent\w*|concomitant|renewal|"
    r"upadacitinib|tofacitinib|baricitinib|enbrel|xeljanz|rinvoq|olumiant)\b",
    re.I,
)


def bound(binding: InitialRaBinding | None, as_of: date | None) -> bool:
    return binding is not None and as_of is not None and as_of >= binding.effective_from


def dated(match: re.Match[str] | None, service: date, months: int) -> bool:
    if match is None:
        return False
    try:
        end = parse(match["end"], default=datetime(service.year, 1, 1)).date()
        start = parse(match["start"], default=datetime(end.year, 1, 1)).date()
    except (ValueError, OverflowError):
        return False
    duration = relativedelta(end, start)
    return start <= end <= service and duration.years * 12 + duration.months >= months


def documented_trial(line: str, service: date) -> str | None:
    match = TRIAL.fullmatch(line) or TRIAL_NARRATIVE.fullmatch(line)
    if match is not None and dated(match, service, 0):
        return match["drug"]
    return None


def age_finding(lines: Evidence, dob: date | None, service: date | None) -> Finding:
    ages = matching(
        lines,
        r"(?:age[: ]+\d{1,3}|\d{1,3}-year-old with rheumatoid arthritis \((?:m05|m06)[.\w]*\))\.?",
    )
    years = relativedelta(service, dob).years if dob and service else -1
    conflicts = tuple(
        c for c in ages if str(years) not in re.findall(r"\d+", c.excerpt.split(" with ")[0])
    )
    return finding(
        "age",
        "Confirm adult age on the service date.",
        ages if 18 <= years <= 125 else (),
        conflicts,
    )


def preferred_findings(lines: Evidence, service: date) -> tuple[Finding, Finding]:
    documented = [
        (cite, documented_trial(cite.excerpt.strip().casefold(), service)) for cite in lines
    ]
    trials = tuple(cite for cite, drug in documented if drug)
    drugs = {drug for _, drug in documented if drug}
    statements = supporting(
        lines, lambda line: bool((m := REACTION.fullmatch(line)) and m["drug"] in drugs)
    )
    contrary = matching(lines, r".*\bno prior preferred adalimumab product trial\.")
    return (
        finding(
            "preferred_trial",
            "Document a dated preferred-product trial and outcome.",
            trials,
            contrary,
        ),
        finding(
            "formulation",
            "Document the prescriber's formulation-specific serious reaction rationale.",
            statements,
        ),
    )


def assess_humira(
    case: CaseRecord, text: str, lines: Evidence, dob: date | None, service: date | None
) -> Assessment:
    age = age_finding(lines, dob, service)
    day = service or date.min
    dmard = supporting(lines, lambda line: dated(DMARD.fullmatch(line), day, 3))
    specialist = matching(
        lines,
        r"(?:i am the treating rheumatologist(?: and request brand humira)?|(?:consultant|requesting clinician): treating rheumatologist)\.?",
    )
    ndcs = matching(lines, r"(?:requested product: )?humira\s*\|\s*ndc 00074-\d{4}-\d{2}\.?")
    other_ndcs = matching(lines, r".*\bndc (?!00074-)\d{5}-\d{4}-\d{2}.*")
    risks = matching(
        lines,
        r".*\b(?:concurrent biologic|concurrent use|renewal request|no rheumatology consultation|no report received)\b.*",
    )
    diagnosis = matching(
        lines,
        r"(?:\d{1,3}-year-old with |diagnosis: |condition: )?rheumatoid arthritis[ ,(]+m0[56](?:\.[a-z0-9]+)?\)?\.?",
    )
    rows: tuple[Finding, ...] = (
        finding("diagnosis", "Document the rheumatoid arthritis indication.", diagnosis),
        age,
        finding("dmard", "Document at least three months of qualifying prior therapy.", dmard),
        finding("specialist", "Confirm rheumatologist prescription or consultation.", specialist),
        finding("product", "Verify Step 2 Humira product identity.", ndcs, other_ndcs),
        *preferred_findings(lines, day),
    )
    cited = {cite for row in rows for cite in row.evidence}
    unresolved = tuple(
        cite
        for cite in lines
        if cite not in cited and (cite in risks or MATERIAL.search(cite.excerpt))
    )
    if unresolved:
        rows += (
            finding("source_review", "Reconcile additional treatment evidence.", (), unresolved),
        )
    return assessment(case, text, DIGEST, "initial_pa", rows)
