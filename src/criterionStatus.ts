import type { CriterionResult } from './types'

export function needsCriterionReview({ status }: CriterionResult): boolean {
  return status === 'needs_review' || status === 'conflict'
}

// The generator accepts evidence findings for applicable criteria only.
export function applicableFindings(criteria: CriterionResult[]) {
  return criteria.filter((c): c is CriterionResult & {
    status: Exclude<CriterionResult['status'], 'not_required'>
  } => c.status !== 'not_required')
}
