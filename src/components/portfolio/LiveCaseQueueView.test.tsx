import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { buildManifest } from '../../capabilities'
import { initialClients } from '../../data/scenarios'
import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import { PortfolioShellSlot } from '../AppShell'
import { EMPTY_LOCAL_CASE_STATE } from './caseQueue'
import { LiveCaseQueueBoard } from './LiveCaseQueueView'
import { LiveCaseWorkspaceView } from './LiveCaseWorkspace'

const CASE_ID = '42010000-0000-4000-8000-000000000001'
const SHA = 'a'.repeat(64)

const LIVE_ITEM: CaseListItem = {
  case_id: CASE_ID,
  patient_ref: 'PT-4201',
  revision: 1,
  data_origin: 'synthetic',
  created_at: '2026-12-01T12:00:00Z',
}

const LIVE_ASSESSMENT = {
  revision: 1,
  ready: false,
  pathway: 'exception_request',
  hold_reason: 'formulary_exclusion',
  blockers: ['pantoprazole'],
  policy_sha256: SHA,
  age_years: 7,
  next_action: 'Document pantoprazole intolerance.',
  findings: [
    {
      criterion_id: 'diagnosis',
      requirement: 'GERD diagnosis documented.',
      status: 'met',
      next_action: null,
      evidence: [
        { source_version_id: 'gi-2026-10-21-v1', source_sha256: SHA, start: 0, end: 16, role: 'patient', excerpt: 'Diagnosis: K21.0.' },
      ],
    },
    {
      criterion_id: 'pantoprazole',
      requirement: 'Pantoprazole trial or contraindication.',
      status: 'missing',
      next_action: 'Document pantoprazole intolerance.',
      evidence: [],
    },
  ],
} as unknown as CaseAssessment

const noop = () => {}
const visibleText = (html: string) =>
  html.replace(/<[^>]+>/g, ' ').replace(/&#x27;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim()

describe('LiveCaseQueueBoard and LiveCaseWorkspaceView', () => {
  it('renders real case rows, /assessment readiness, raw unknown pathway/hold_reason, blockers, next_action, and Load more', () => {
    const html = renderToStaticMarkup(
      <LiveCaseQueueBoard
        items={[LIVE_ITEM]}
        assessmentsByCaseId={{ [CASE_ID]: LIVE_ASSESSMENT }}
        assessmentErrorsByCaseId={{}}
        loading={false}
        loadingMore={false}
        error={null}
        nextCursor="cursor_next"
        onSelectCase={noop}
        onLoadMore={noop}
        onRefresh={noop}
      />,
    )
    const text = visibleText(html)
    expect(text).toContain('PT-4201')
    expect(text).toContain(CASE_ID)
    expect(text).toContain('Blocked — review required')
    expect(text).toContain('exception_request')
    expect(text).toContain('formulary_exclusion')
    expect(text).toContain('pantoprazole')
    expect(text).toContain('Document pantoprazole intolerance.')
    expect(text).toContain('1/2 Met')
    expect(text).toContain('Load more')
    expect(text).not.toContain('Margaret Vance')

    const refreshingText = visibleText(
      renderToStaticMarkup(
        <LiveCaseQueueBoard
          items={[LIVE_ITEM]}
          assessmentsByCaseId={{ [CASE_ID]: LIVE_ASSESSMENT }}
          assessmentErrorsByCaseId={{}}
          loading={true}
          loadingMore={false}
          error={null}
          nextCursor="cursor_old"
          onSelectCase={noop}
          onLoadMore={noop}
          onRefresh={noop}
        />,
      ),
    )
    expect(refreshingText).not.toContain('Load more')
  })

  it('renders empty and error states without leaking fixture patients', () => {
    const emptyText = visibleText(
      renderToStaticMarkup(
        <LiveCaseQueueBoard
          items={[]}
          assessmentsByCaseId={{}}
          assessmentErrorsByCaseId={{}}
          loading={false}
          loadingMore={false}
          error={null}
          nextCursor={null}
          onSelectCase={noop}
          onLoadMore={noop}
          onRefresh={noop}
        />,
      ),
    )
    expect(emptyText).toContain('No cases available')
    expect(emptyText).not.toContain('Margaret Vance')

    const errText = visibleText(
      renderToStaticMarkup(
        <LiveCaseQueueBoard
          items={[]}
          assessmentsByCaseId={{}}
          assessmentErrorsByCaseId={{}}
          loading={false}
          loadingMore={false}
          error="Backend request failed: 503"
          nextCursor={null}
          onSelectCase={noop}
          onLoadMore={noop}
          onRefresh={noop}
        />,
      ),
    )
    expect(errText).toContain('Backend request failed: 503')
    expect(errText).toContain('Retry')
  })

  it('renders LiveCaseWorkspaceView checklist and EvidencePane without a fixture ScenarioConfig', () => {
    const html = renderToStaticMarkup(
      <LiveCaseWorkspaceView
        item={LIVE_ITEM}
        assessment={LIVE_ASSESSMENT}
        assessmentLoading={false}
        assessmentError={null}
        onBack={noop}
      />,
    )
    expect(html).toContain('id="tour-criteria-checklist"')
    const text = visibleText(html)
    expect(text).toContain('Back to Queue')
    expect(text).toContain('PT-4201')
    expect(text).toContain('backend assessment rev 1')
    expect(text).toContain('Criteria Met')
    expect(text).toContain('Blockers: pantoprazole')
    expect(text).toContain('exception_request')
    expect(text).toContain('formulary_exclusion')
  })
})

describe('PortfolioShellSlot live vs static/demo composition', () => {
  const staticHandlers = {
    clients: initialClients,
    onOpenCase: noop,
    onQuickApprove: noop,
    onPayerDecision: noop,
    onUpdateClientStatus: noop,
    onCaseOpenChange: noop,
    onInspectInBuild: noop,
    activeScenarioOverride: undefined,
    queueResetNonce: 0,
  }

  it('shows LIVE chip and LiveCaseQueueView without simulated banner when live session and O7_portfolio_queue === live', () => {
    const live = { csrfToken: 'tok', userId: 'reviewer', onLogout: noop, onExpire: noop }
    const html = renderToStaticMarkup(
      <PortfolioShellSlot live={live} manifest={buildManifest(true)} {...staticHandlers} />,
    )
    const text = visibleText(html)
    expect(text).toContain('LIVE')
    expect(text).toContain('Case Queue')
    expect(text).not.toContain('Fixture-driven case queue')
    expect(text).not.toContain('Margaret Vance')
  })

  it('preserves static/demo SplitPortfolioView unchanged with no new banner when live is omitted', () => {
    const manifest = buildManifest(false)
    const html = renderToStaticMarkup(
      <PortfolioShellSlot manifest={manifest} {...staticHandlers} />,
    )
    const text = visibleText(html)
    expect(text).toContain('Esomeprazole Susp.')
    expect(text).toContain('Margaret Vance')
    expect(text).not.toContain('Fixture-driven case queue')
    expect(text).not.toContain('LIVE')
    void EMPTY_LOCAL_CASE_STATE
  })
})
