"""Cited patient-record findings for versioned initial PA criteria."""

import re
from collections.abc import Callable

from cases.assessment_records import Assessment, Citation, Finding
from models.case_evidence import CaseRecord

Evidence = tuple[Citation, ...]


def supporting(lines: Evidence, accepts: Callable[[str], bool]) -> Evidence:
    return tuple(line for line in lines if accepts(line.excerpt.strip().casefold()))


def matching(lines: Evidence, pattern: str) -> Evidence:
    return supporting(lines, lambda text: re.fullmatch(pattern, text) is not None)


def finding(key: str, requirement: str, evidence: Evidence, conflicts: Evidence = ()) -> Finding:
    if conflicts:
        return Finding(
            key, requirement, "conflict", "Requires review.", requirement, evidence + conflicts
        )
    if evidence:
        return Finding(key, requirement, "met", "Documented in the chart.", None, evidence)
    return Finding(key, requirement, "missing", "Requires documentation.", requirement, ())


def assessment(
    case: CaseRecord, text: str, digest: str, pathway: str, rows: tuple[Finding, ...]
) -> Assessment:
    blocked = tuple(row for row in rows if row.status != "met")
    return Assessment(
        case,
        text,
        digest,
        rows,
        not blocked,
        None if blocked else pathway,
        tuple(row.criterion_id for row in blocked),
        blocked[0].next_action if blocked else None,
    )
