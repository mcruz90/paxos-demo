import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import type { CaseAssessment, CaseAttachment, CaseListItem, DiscoveryResults, FullTextResult } from '../../lib/wire'
import { guardDiscoveryForCase } from './caseDiscoveryCache'
import { DiscoveryEvidencePanel, type CaseDiscoveryRailProps } from './DiscoveryEvidencePanel'
import { EvidencePane } from './EvidencePane'
import { LiveCaseWorkspace, LiveCaseWorkspaceView } from './LiveCaseWorkspace'

const CASE_A = '42010000-0000-4000-8000-000000000001'
const CASE_B = '42020000-0000-4000-8000-000000000002'
const SHA = 'a'.repeat(64)

const ITEM_B: CaseListItem = { case_id: CASE_B, patient_ref: 'PT-B', revision: 1, created_at: '2026-12-01T12:00:00Z' }
const ASSESSMENT_B: CaseAssessment = {
  revision: 4, ready: false, pathway: 'swallowing', blockers: [], policy_sha256: SHA,
  age_years: 7, next_action: null, findings: [],
}

const RESULT_A: FullTextResult = {
  availability: 'full_text', category: 'clinical_note', content_sha256: SHA,
  start: 0, end: 18, excerpt: 'LEAKED_CASE_A_EXCERPT', result_id: 'res-a',
  source_id: 'case-a-source', source_version_id: 'case-a-v1', title: 'LEAKED_CASE_A_TITLE',
}
const RESULTS_A: DiscoveryResults = { query_id: 'qa', query: 'case-a-query', revision: 1, items: [RESULT_A] }
const ATT_A: CaseAttachment = { attachment_id: 'att-a', actor_id: 'dr.a', attached_at: '2026-12-01T00:00:00Z', item: RESULT_A, role: 'patient_evidence' }

const noop = () => {}
const asyncNoop = async () => {}

function makeRail(caseKey: string): CaseDiscoveryRailProps {
  return {
    caseKey,
    queryInput: 'LEAKED_CASE_A_QUERY',
    setQueryInput: noop,
    results: RESULTS_A,
    attachments: [ATT_A],
    attachmentsError: null,
    discoveryError: 'LEAKED_CASE_A_ERROR',
    actionError: null,
    isSearching: false,
    isLoadingAttachments: false,
    busyActionKey: null,
    inspectedItem: RESULT_A,
    onInspectItem: noop,
    onSearch: asyncNoop,
    onAttach: asyncNoop,
    onRemove: asyncNoop,
  }
}

describe('FE-07 effective assessment revision badge', () => {
  it('displays effectiveAssessment revision instead of stale queue-row item.revision', () => {
    const viewHtml = renderToStaticMarkup(
      <LiveCaseWorkspaceView
        item={ITEM_B} assessment={ASSESSMENT_B} assessmentLoading={false}
        assessmentError={null} onBack={noop}
      />,
    )
    expect(viewHtml).toContain('rev 4')
    expect(viewHtml).not.toContain('>rev 1<')

    const liveHtml = renderToStaticMarkup(
      <LiveCaseWorkspace
        item={ITEM_B} cachedAssessment={ASSESSMENT_B}
        live={{ csrfToken: 'tok', userId: 'rev', onLogout: noop, onExpire: noop }} onBack={noop}
      />,
    )
    expect(liveHtml).toContain('rev 4')
    expect(liveHtml).not.toContain('>rev 1<')
  })
})

describe('FE-G01 render-layer guard in LiveCaseWorkspaceView', () => {
  it('drops discovery props when caseKey does not match visible item', () => {
    const html = renderToStaticMarkup(
      <LiveCaseWorkspaceView
        item={ITEM_B} assessment={ASSESSMENT_B} assessmentLoading={false}
        assessmentError={null} discovery={makeRail(`PT-A:${CASE_A}`)} onBack={noop}
      />,
    )
    expect(html).not.toContain('LEAKED_CASE_A_TITLE')
    expect(html).not.toContain('LEAKED_CASE_A_EXCERPT')
    expect(html).not.toContain('LEAKED_CASE_A_ERROR')
    expect(html).not.toContain('Discover (1)')
  })
})

describe('FE-G01 render-layer guard in EvidencePane and DiscoveryEvidencePanel', () => {
  it('drops mismatched discovery props and renders matching caseKey normally', () => {
    const railA = makeRail(`PT-A:${CASE_A}`)
    const paneHtml = renderToStaticMarkup(
      <EvidencePane
        phi={null} showCitations={true} onToggleCitations={noop}
        citeView="discovery" setCiteView={noop} activeCiteIndex={null} onSelectCiteIndex={noop}
        activeDocId={null} onSelectDoc={noop} assessment={ASSESSMENT_B}
        discovery={railA} expectedCaseKey={`PT-B:${CASE_B}`}
      />,
    )
    expect(paneHtml).not.toContain('LEAKED_CASE_A_TITLE')
    expect(paneHtml).not.toContain('LEAKED_CASE_A_QUERY')

    const panelMismatch = renderToStaticMarkup(
      <DiscoveryEvidencePanel discovery={railA} expectedCaseKey={`PT-B:${CASE_B}`} />,
    )
    expect(panelMismatch).toBe('')

    const panelMatch = renderToStaticMarkup(
      <DiscoveryEvidencePanel discovery={makeRail(`PT-B:${CASE_B}`)} expectedCaseKey={`PT-B:${CASE_B}`} />,
    )
    expect(panelMatch).toContain('LEAKED_CASE_A_TITLE')

    const panelEmptyExpected = renderToStaticMarkup(
      <DiscoveryEvidencePanel discovery={railA} expectedCaseKey="" />,
    )
    expect(panelEmptyExpected).toBe('')

    const panelEmptyKey = renderToStaticMarkup(
      <DiscoveryEvidencePanel discovery={makeRail('')} expectedCaseKey={`PT-B:${CASE_B}`} />,
    )
    expect(panelEmptyKey).toBe('')
  })
})

describe('B1 review fix 4: drop discovery when expectedCaseKey is missing or empty', () => {
  it('rejects undefined or empty expectedCaseKey in guard, DiscoveryEvidencePanel, and EvidencePane', () => {
    const railA = makeRail(`PT-A:${CASE_A}`)
    expect(guardDiscoveryForCase(railA, undefined)).toBeUndefined()
    expect(guardDiscoveryForCase(railA, '')).toBeUndefined()

    const missingPanelHtml = renderToStaticMarkup(
      <DiscoveryEvidencePanel discovery={railA} expectedCaseKey={undefined as unknown as string} />,
    )
    expect(missingPanelHtml).toBe('')

    const missingPaneHtml = renderToStaticMarkup(
      <EvidencePane
        phi={null} showCitations={true} onToggleCitations={noop}
        citeView="discovery" setCiteView={noop} activeCiteIndex={null} onSelectCiteIndex={noop}
        activeDocId={null} onSelectDoc={noop} assessment={ASSESSMENT_B}
        discovery={railA} expectedCaseKey={undefined as unknown as string}
      />,
    )
    expect(missingPaneHtml).not.toContain('LEAKED_CASE_A_TITLE')
    expect(missingPaneHtml).not.toContain('LEAKED_CASE_A_QUERY')
    expect(missingPaneHtml).not.toContain('Discover (1)')
  })
})
