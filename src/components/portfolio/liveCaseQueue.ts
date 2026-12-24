import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import { formatAssessmentReadinessLabel } from './caseAssessment'

export interface LiveCaseSummary {
  readinessLabel: string
  ready: boolean
  pathway: string | null
  holdReason: string | null
  blockers: string[]
  holdNotes: string[]
  nextAction: string | null
  metCount: number
  totalCount: number
}

export function assessmentCacheKey(item: Pick<CaseListItem, 'patient_ref' | 'case_id' | 'revision'>): string {
  return `${item.patient_ref}:${item.case_id}:${item.revision}`
}

export function mergeCasePages(existing: CaseListItem[], incoming: CaseListItem[]): CaseListItem[] {
  const byId = new Map<string, CaseListItem>()
  const order: string[] = []
  for (const row of existing) {
    byId.set(row.case_id, row)
    order.push(row.case_id)
  }
  for (const row of incoming) {
    if (!byId.has(row.case_id)) order.push(row.case_id)
    byId.set(row.case_id, row)
  }
  return order.map(id => byId.get(id)!)
}

export function readRawHoldReason(assessment: CaseAssessment): string | null {
  const raw = (assessment as Record<string, unknown>).hold_reason
  return typeof raw === 'string' && raw.trim().length > 0 ? raw : null
}

export function summarizeLiveAssessment(assessment: CaseAssessment): LiveCaseSummary {
  const holdNotes: string[] = []
  if (assessment.dose_review?.status === 'staff_review_hold') {
    holdNotes.push(`Dose hold (${assessment.dose_review.status}): ${assessment.dose_review.finding}`)
  }
  if (assessment.duration_approval?.finding) {
    holdNotes.push(`Duration approval: ${assessment.duration_approval.finding}`)
  }

  return {
    readinessLabel: formatAssessmentReadinessLabel(assessment),
    ready: assessment.ready,
    pathway: typeof assessment.pathway === 'string' && assessment.pathway.length > 0 ? assessment.pathway : null,
    holdReason: readRawHoldReason(assessment),
    blockers: assessment.blockers,
    holdNotes,
    nextAction: assessment.dose_review?.next_action?.question ?? assessment.next_action ?? null,
    metCount: assessment.findings.filter(f => f.status === 'met').length,
    totalCount: assessment.findings.length,
  }
}
