"""Group A non-solid medication criteria, UHC P 2040-40."""

import re

from cases.assessment_evidence import Evidence, assessment, finding, matching
from cases.assessment_records import Assessment
from models.case_evidence import CaseRecord

DIGEST = "cb1023343f7fb5679c368511397189b170a53650494b9b3c23625e4a5cb947cf"
SOLIDS = r"(?:whole )?(?:tablets?|capsules?)(?: or (?:tablets?|capsules?))?(?: whole)?"
CAUSE = r"(?:dysphagia|age|oral[/ ]motor difficulties|motor difficulties)"
SWALLOW = (
    rf"(?:(?:child|patient) is (?:one|two|three|four|five|six|seven|eight|nine|ten|\d{{1,3}})(?: years? old)?\. )?(?:{CAUSE} prevents swallowing {SOLIDS}|"
    rf"(?:patient (?:is )?)?(?:unable to|cannot) swallow {SOLIDS} (?:due to|because of) {CAUSE})\.?"
)
TUBE = r"(?:medications? (?:are )?(?:administered|given) via (?:a )?feeding tube|patient uses a feeding tube for medications?)\.?"


def assess_granules(case: CaseRecord, text: str, lines: Evidence) -> Assessment:
    swallow = matching(lines, SWALLOW)
    tube = matching(lines, TUBE)
    negative = matching(lines, rf".*\b(?:able to|can|tolerates) swallow(?:ing)? {SOLIDS}\.?")
    no_tube = matching(lines, r".*\b(?:no feeding tube|not administered via feeding tube)\.?")
    unresolved = tuple(
        c
        for c in lines
        if c not in (*swallow, *tube, *negative, *no_tube)
        and re.search(
            r"\b(?:swallow(?:s|ing)?|tablets?|capsules?|feeding tube|dysphagia)\b", c.excerpt, re.I
        )
        and not re.fullmatch(r"(?:speech and )?swallowing evaluation", c.excerpt.strip(), re.I)
    )
    if unresolved:
        row = finding(
            "source_review", "Reconcile the swallowing or feeding-tube evidence.", (), unresolved
        )
        return assessment(case, text, DIGEST, "swallowing", (row,))
    if swallow or not tube:
        row = finding(
            "swallowing",
            "Document inability to ingest solid dosage forms.",
            swallow,
            negative if swallow else (),
        )
    else:
        row = finding(
            "feeding_tube", "Document medication administration via feeding tube.", tube, no_tube
        )
    return assessment(case, text, DIGEST, row.criterion_id, (row,))
