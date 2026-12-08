import { useState } from 'react'
import { ArrowLeft } from 'lucide-react'
import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import type { LiveShellSession } from '../live/SessionGate'
import { formatAgeAtRequest } from './caseAssessment'
import { discoveryCaseKey } from './caseDiscovery'
import { type DiscoveryCache, guardDiscoveryForCase } from './caseDiscoveryCache'
import { EMPTY_LOCAL_CASE_STATE } from './caseQueue'
import type { CriterionActions } from './CriterionRow'
import type { CaseDiscoveryRailProps } from './DiscoveryEvidencePanel'
import { EvidencePane, type EvidenceRailView } from './EvidencePane'
import { readRawHoldReason } from './liveCaseQueue'
import { PreviewChecklistTab } from './PreviewChecklistTab'
import { useCaseAssessment } from './useCaseAssessment'
import { useCaseDiscovery } from './useCaseDiscovery'

const noop = () => {}
const NOOP_CRITERION_ACTIONS: CriterionActions = {
  stageDispatch: noop, cancelDispatch: noop, confirmDispatch: noop,
  startOverride: noop, cancelOverride: noop, applyOverride: noop, setOverrideInput: noop,
}

function LiveCaseHeaderBadges({ item, assessment }: { item: CaseListItem; assessment: CaseAssessment | null }) {
  const pathway = assessment && typeof assessment.pathway === 'string' && assessment.pathway.length > 0
    ? assessment.pathway
    : null
  const holdReason = assessment ? readRawHoldReason(assessment) : null
  const displayRevision = assessment?.revision ?? item.revision

  return (
    <div className="flex flex-wrap items-center gap-2">
      <h2 className="text-base font-bold text-white font-mono">{item.patient_ref}</h2>
      <span className="text-xs font-mono text-slate-400 truncate">{item.case_id}</span>
      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-slate-300">
        rev {displayRevision}
      </span>
      {pathway && (
        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 text-sky-300">
          pathway: {pathway}
        </span>
      )}
      {holdReason && (
        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300">
          hold_reason: {holdReason}
        </span>
      )}
    </div>
  )
}

function LiveCaseHeader({
  item, assessment, onBack,
}: {
  item: CaseListItem; assessment: CaseAssessment | null; onBack: () => void
}) {
  return (
    <div className="px-6 py-4 border-b border-slate-800 bg-slate-900/40 flex flex-wrap items-center justify-between gap-3 shrink-0">
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button" onClick={onBack}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-xs font-semibold text-slate-200 hover:bg-slate-800 transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to Queue
        </button>
        <div className="min-w-0">
          <LiveCaseHeaderBadges item={item} assessment={assessment} />
          <p className="text-xs text-slate-400 mt-0.5 flex flex-wrap items-center gap-2">
            <span>Created {item.created_at}</span>
            {assessment && (
              <>
                <span className="text-slate-600">·</span>
                <span>{formatAgeAtRequest(assessment.age_years)}</span>
              </>
            )}
          </p>
        </div>
      </div>
    </div>
  )
}

function LiveCaseAssessmentBody({
  assessment, assessmentLoading, assessmentError, activeCiteIndex, onSelectCiteIndex,
}: {
  assessment: CaseAssessment | null; assessmentLoading: boolean; assessmentError: string | null
  activeCiteIndex: number | null; onSelectCiteIndex: (idx: number | null) => void
}) {
  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-4">
      {assessmentLoading && !assessment && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/40 px-4 py-3 text-xs text-slate-300">
          Loading backend assessment…
        </div>
      )}
      {assessmentError && (
        <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-xs text-red-200">
          Backend assessment error: {assessmentError}
        </div>
      )}
      {assessment && (
        <PreviewChecklistTab
          activity={[]} sortedCriteria={[]} progress={{ satisfied: 0, total: 0, awaitingDocs: 0 }}
          localState={EMPTY_LOCAL_CASE_STATE} actions={NOOP_CRITERION_ACTIONS}
          selectedCiteIndex={activeCiteIndex} onSelectCiteIndex={onSelectCiteIndex} assessment={assessment}
        />
      )}
    </div>
  )
}

export function LiveCaseWorkspaceView({
  item, assessment, assessmentLoading, assessmentError, discovery, onBack,
}: {
  item: CaseListItem; assessment: CaseAssessment | null; assessmentLoading: boolean
  assessmentError: string | null; discovery?: CaseDiscoveryRailProps; onBack: () => void
}) {
  const [showCitations, setShowCitations] = useState(true)
  const [citeView, setCiteView] = useState<EvidenceRailView>('source')
  const [activeCiteIndex, setActiveCiteIndex] = useState<number | null>(null)
  const [activeDocId, setActiveDocId] = useState<string | null>(null)

  const visibleCaseKey = discoveryCaseKey(item.patient_ref, item.case_id)
  const guardedDiscovery = guardDiscoveryForCase(discovery, visibleCaseKey)

  return (
    <div className="flex-1 flex overflow-hidden min-h-0">
      <div className="flex-1 flex flex-col overflow-hidden min-w-0 bg-slate-950/30">
        <LiveCaseHeader item={item} assessment={assessment} onBack={onBack} />
        <LiveCaseAssessmentBody
          assessment={assessment} assessmentLoading={assessmentLoading} assessmentError={assessmentError}
          activeCiteIndex={activeCiteIndex} onSelectCiteIndex={setActiveCiteIndex}
        />
      </div>
      <EvidencePane
        phi={null} showCitations={showCitations} onToggleCitations={() => setShowCitations(v => !v)}
        citeView={citeView} setCiteView={setCiteView} activeCiteIndex={activeCiteIndex}
        onSelectCiteIndex={setActiveCiteIndex} activeDocId={activeDocId} onSelectDoc={setActiveDocId}
        assessment={assessment} discovery={guardedDiscovery} expectedCaseKey={visibleCaseKey}
      />
    </div>
  )
}

export function LiveCaseWorkspace({
  item, cachedAssessment, live, discoveryCache, onBack,
}: {
  item: CaseListItem; cachedAssessment: CaseAssessment | null; live: LiveShellSession
  discoveryCache?: DiscoveryCache; onBack: () => void
}) {
  const target = { patientRef: item.patient_ref, backendCaseId: item.case_id }
  const { assessment, loading, error } = useCaseAssessment(target, live)
  const effectiveAssessment = assessment ?? cachedAssessment
  const discovery = useCaseDiscovery(
    target, live, effectiveAssessment?.revision ?? item.revision, discoveryCache,
  )

  return (
    <LiveCaseWorkspaceView
      item={item} assessment={effectiveAssessment} assessmentLoading={loading}
      assessmentError={error} discovery={discovery} onBack={onBack}
    />
  )
}
