import { describe, expect, it } from 'vitest'
import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import { assessmentCacheKey, mergeCasePages, readRawHoldReason, summarizeLiveAssessment } from './liveCaseQueue'
import liveCaseQueueSource from './liveCaseQueue.ts?raw'
import liveControllerSource from './liveCaseQueueController.ts?raw'
import liveQueueViewSource from './LiveCaseQueueView.tsx?raw'
import liveWorkspaceSource from './LiveCaseWorkspace.tsx?raw'
import useLiveCaseQueueSource from './useLiveCaseQueue.ts?raw'

const SHA = 'a'.repeat(64)

const BASE_ASSESSMENT: CaseAssessment = {
  revision: 1,
  ready: false,
  pathway: null,
  blockers: ['sources'],
  policy_sha256: SHA,
  age_years: 7,
  next_action: 'Attach documented patient records to assess eligibility.',
  findings: [
    {
      criterion_id: 'diagnosis',
      requirement: 'Diagnosis compatible with pediatric GERD policy.',
      status: 'missing',
      next_action: 'Document confirmed GERD diagnosis.',
      evidence: [],
    },
  ],
}

describe('liveCaseQueue pure helpers and W-09 boundaries', () => {
  it('merges pages idempotently by case_id preserving order', () => {
    const a: CaseListItem = { data_origin: 'synthetic', case_id: 'c1', patient_ref: 'PT-1', revision: 1, created_at: '2026-12-01T10:00:00Z' }
    const b: CaseListItem = { data_origin: 'synthetic', case_id: 'c2', patient_ref: 'PT-2', revision: 1, created_at: '2026-12-01T09:00:00Z' }
    const bUpdated: CaseListItem = { data_origin: 'synthetic', case_id: 'c2', patient_ref: 'PT-2', revision: 2, created_at: '2026-12-01T09:00:00Z' }
    const c: CaseListItem = { data_origin: 'synthetic', case_id: 'c3', patient_ref: 'PT-3', revision: 1, created_at: '2026-12-01T08:00:00Z' }

    const merged = mergeCasePages([a, b], [bUpdated, c])
    expect(merged.map(row => `${row.case_id}:r${row.revision}`)).toEqual(['c1:r1', 'c2:r2', 'c3:r1'])
    expect(assessmentCacheKey(bUpdated)).toBe('PT-2:c2:2')
  })

  it('summarizes readiness, blockers, hold notes, and nextAction strictly from /assessment', () => {
    const blocked = summarizeLiveAssessment({
      ...BASE_ASSESSMENT,
      blockers: ['policy_review', 'sources'],
      dose_review: {
        status: 'staff_review_hold',
        finding: 'Dose unit requires coordinator verification.',
        next_action: { question: 'Verify prescribed dose units against chart.', suggested_reply: '' },
      } as unknown as CaseAssessment['dose_review'],
      duration_approval: {
        finding: '28 of 56 days approved.',
      } as unknown as CaseAssessment['duration_approval'],
    })
    expect(blocked.readinessLabel).toBe('Blocked — review required')
    expect(blocked.blockers).toEqual(['policy_review', 'sources'])
    expect(blocked.holdNotes).toContain('Dose hold (staff_review_hold): Dose unit requires coordinator verification.')
    expect(blocked.holdNotes).toContain('Duration approval: 28 of 56 days approved.')
    expect(blocked.nextAction).toBe('Verify prescribed dose units against chart.')
    expect(blocked.metCount).toBe(0)
    expect(blocked.totalCount).toBe(1)

    const noPa = summarizeLiveAssessment({
      ...BASE_ASSESSMENT,
      ready: false,
      pathway: 'no_pa_required',
      blockers: [],
      next_action: 'Ask payer to reprocess claim.',
    })
    expect(noPa.readinessLabel).toBe('No PA required for this request')
    expect(noPa.nextAction).toBe('Ask payer to reprocess claim.')
  })

  it('passes through unknown pathway strings and optional hold_reason verbatim without crashing (T-35 forward-compat)', () => {
    const t35Shaped = {
      ...BASE_ASSESSMENT,
      ready: false,
      pathway: 'exception_request',
      hold_reason: 'formulary_exclusion',
      blockers: ['policy'],
      next_action: 'Route as formulary exception request.',
    } as unknown as CaseAssessment

    expect(readRawHoldReason(t35Shaped)).toBe('formulary_exclusion')
    const summary = summarizeLiveAssessment(t35Shaped)
    expect(summary.pathway).toBe('exception_request')
    expect(summary.holdReason).toBe('formulary_exclusion')
    expect(summary.readinessLabel).toBe('Blocked — review required')
    expect(summary.nextAction).toBe('Route as formulary exception request.')

    const unknownPathway = {
      ...BASE_ASSESSMENT,
      pathway: 'swallowing_or_feeding_tube',
    } as unknown as CaseAssessment
    expect(summarizeLiveAssessment(unknownPathway).pathway).toBe('swallowing_or_feeding_tube')
  })

  it('never calls /api/reviews/pending or imports fixture initialClients (W-09 rule)', () => {
    for (const src of [
      liveCaseQueueSource,
      liveControllerSource,
      useLiveCaseQueueSource,
      liveQueueViewSource,
      liveWorkspaceSource,
    ]) {
      expect(src).not.toContain('getPendingReviews')
      expect(src).not.toContain('/api/reviews/pending')
      expect(src).not.toContain('initialClients')
    }
  })
})
