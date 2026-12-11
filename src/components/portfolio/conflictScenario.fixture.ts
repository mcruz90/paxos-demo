import type { CriterionResult, ScenarioConfig } from '../../types'
import { scenarios } from '../../data/scenarios'

const conflict: CriterionResult = {
  rule: { type: 'safety', label: 'Conflicting chart history' },
  status: 'conflict',
  note: 'The consult and discharge history disagree.',
  docSource: 'Consult and discharge summary',
  conflictSources: [
    { source: 'Hepatology Consult, p.1', claim: 'History absent.' },
    { source: 'Discharge Summary, p.2', claim: 'History present.' },
  ],
}

const base = scenarios['gilead-livdelzi']
export const conflictScenario: ScenarioConfig = {
  ...base,
  criteriaResults: [...base.criteriaResults, conflict],
}
