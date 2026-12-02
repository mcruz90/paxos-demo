import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { DEFAULT_EVAL_SNAPSHOT, type EvalSnapshot } from '../../data/evalSnapshot'
import { PolicyCoverageSnapshotCard } from './PolicyCoverageSnapshotCard'

function visibleText(html: string): string {
  return html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim()
}

function makeSnapshotWithPolicyCoverage(): EvalSnapshot {
  const snap = structuredClone(DEFAULT_EVAL_SNAPSHOT!) as unknown as Record<string, any>
  snap.generated_at = '2026-11-30T15:17:10-05:00'
  snap.policy_coverage = {
    state: 'defined',
    decision: { number: '0053', status: 'Accepted (May, 2026-11-30)' },
    source_snapshot: {
      accepted_run: 'source-watch-20261001T141437Z',
      snapshot_date: '2026-10-01',
    },
    age_limits_days: {
      may_be_out_of_date: 45,
      out_of_date: 90,
    },
    counts: {
      source_on_file: 2,
      not_on_file: 1,
      payers: 2,
      pathways: 2,
      drugs: 3,
      drugs_with_rxcui: 2,
      drug_template_pairs: 3,
      by_payer: {
        Aetna: 1,
        Cigna: 1,
      },
      by_rule: {
        formulary_exclusion: 2,
        insufficient_clinical_info: 2,
      },
    },
    templates: [],
    not_on_file: [
      {
        key: 'PayerX | pathway_y | drug_z',
        why: 'no accepted ok snapshot of its own source URL',
      },
    ],
    not_built: [
      {
        id: 'plan_level',
        name: 'Coverage per plan',
        why: 'Not built. Templates name a payer and a drug pathway, not a plan.',
      },
      {
        id: 'policy_friction',
        name: 'Payer policy friction',
        why: 'Not measured. No denial or approval rate per payer is stored.',
      },
    ],
  }
  return snap as EvalSnapshot
}

describe('PolicyCoverageSnapshotCard (decision 0053 snapshot age & coverage)', () => {
  it('renders Example label, exact coverage wording, counts, and no age warning at 45 days', () => {
    const snap = makeSnapshotWithPolicyCoverage()
    const text = visibleText(
      renderToStaticMarkup(<PolicyCoverageSnapshotCard snapshot={snap} asOfDate="2026-11-15" />),
    )

    expect(text).toContain('Example')
    expect(text).toContain('Source document on file, accepted 2026-10-01. Criteria not compared with the document.')
    expect(text).toContain('Templates on file: 2')
    expect(text).not.toContain('May be out of date')
    expect(text).not.toContain('Out of date')
  })

  it('shows May be out of date warning at 46 and 90 days while keeping counts visible', () => {
    const snap = makeSnapshotWithPolicyCoverage()
    const day46 = visibleText(
      renderToStaticMarkup(<PolicyCoverageSnapshotCard snapshot={snap} asOfDate="2026-11-16" />),
    )
    expect(day46).toContain('May be out of date: source snapshot is 46 days old')
    expect(day46).toContain('Templates on file: 2')

    const day90 = visibleText(
      renderToStaticMarkup(<PolicyCoverageSnapshotCard snapshot={snap} asOfDate="2026-12-30" />),
    )
    expect(day90).toContain('May be out of date: source snapshot is 90 days old')
    expect(day90).toContain('Templates on file: 2')
  })

  it('shows Out of date at 91 days and does not present counts as current', () => {
    const snap = makeSnapshotWithPolicyCoverage()
    const day91 = visibleText(
      renderToStaticMarkup(<PolicyCoverageSnapshotCard snapshot={snap} asOfDate="2026-12-31" />),
    )
    expect(day91).toContain('Out of date')
    expect(day91).not.toContain('Templates on file: 2')
    expect(day91).not.toContain('Drug-template pairs: 3')
  })

  it('does not show counts or age warning when state is not defined', () => {
    const snap = makeSnapshotWithPolicyCoverage() as unknown as Record<string, any>
    snap.policy_coverage.state = 'not_built'
    snap.policy_coverage.counts = null
    snap.policy_coverage.source_snapshot = { accepted_run: null, snapshot_date: null }
    snap.policy_coverage.not_on_file = []

    const text = visibleText(
      renderToStaticMarkup(
        <PolicyCoverageSnapshotCard snapshot={snap as EvalSnapshot} asOfDate="2026-12-31" />,
      ),
    )
    expect(text).toContain('not_built')
    expect(text).not.toContain('Templates on file:')
    expect(text).not.toContain('May be out of date')
    expect(text).not.toContain('Out of date')
    expect(text).not.toContain('Source document on file')
  })

  it('warns and hides current counts when snapshot_date is in the future relative to asOfDate', () => {
    const snap = makeSnapshotWithPolicyCoverage()
    const text = visibleText(
      renderToStaticMarkup(<PolicyCoverageSnapshotCard snapshot={snap} asOfDate="2026-09-30" />),
    )
    expect(text).toMatch(/future/i)
    expect(text).not.toContain('Templates on file: 2')
    expect(text).not.toContain('Drug-template pairs: 3')
    expect(text).not.toContain('0 days old')
  })

  it('lists not_on_file templates with reason without counting them in source_on_file', () => {
    const snap = makeSnapshotWithPolicyCoverage()
    const text = visibleText(
      renderToStaticMarkup(<PolicyCoverageSnapshotCard snapshot={snap} asOfDate="2026-11-15" />),
    )
    expect(text).toContain('Templates on file: 2')
    expect(text).toContain('Not on file (not counted): 1')
    expect(text).toContain('PayerX | pathway_y | drug_z')
    expect(text).toContain('no accepted ok snapshot of its own source URL')
  })
})
