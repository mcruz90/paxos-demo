import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowRight, CheckCircle2, RefreshCw } from 'lucide-react'
import type { CaseAssessment, CaseListItem } from '../../lib/wire'
import type { LiveShellSession } from '../live/SessionGate'
import { type LiveCaseSummary, summarizeLiveAssessment } from './liveCaseQueue'
import { LiveCaseWorkspace } from './LiveCaseWorkspace'
import { useDiscoveryCache } from './useCaseDiscovery'
import { useLiveCaseQueue } from './useLiveCaseQueue'

function LiveCaseReadinessCell({
  summary,
  assessmentError,
}: {
  summary: LiveCaseSummary | null
  assessmentError?: string
}) {
  if (!summary) {
    return assessmentError
      ? <p className="text-xs text-red-300 truncate">Assessment unavailable: {assessmentError}</p>
      : <p className="text-xs text-slate-500">Loading assessment…</p>
  }
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className={`inline-flex items-center gap-1 font-semibold ${summary.ready ? 'text-emerald-300' : 'text-amber-300'}`}>
          {summary.ready ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
          {summary.readinessLabel}
        </span>
        <span className="font-mono text-[11px] text-slate-400">{summary.metCount}/{summary.totalCount} Met</span>
        {summary.blockers.length > 0 && (
          <span className="text-[11px] font-mono text-slate-400">Blockers: {summary.blockers.join(', ')}</span>
        )}
      </div>
      {summary.holdNotes.map((note, idx) => (
        <p key={idx} className="text-[11px] text-amber-200 truncate">{note}</p>
      ))}
      {summary.nextAction && (
        <p className="text-xs text-slate-300 truncate" title={summary.nextAction}>{summary.nextAction}</p>
      )}
    </>
  )
}

function LiveCaseRow({
  item, assessment, assessmentError, onSelect,
}: {
  item: CaseListItem; assessment?: CaseAssessment; assessmentError?: string; onSelect: () => void
}) {
  const summary = assessment ? summarizeLiveAssessment(assessment) : null
  const borderAccent = summary
    ? summary.ready ? 'border-l-4 border-l-emerald-500' : 'border-l-4 border-l-amber-500'
    : 'border-l-4 border-l-slate-700'

  return (
    <button
      type="button" data-case-id={item.case_id} data-patient-ref={item.patient_ref} onClick={onSelect}
      className={`group w-full text-left px-4 py-3.5 transition-colors grid grid-cols-1 lg:grid-cols-12 gap-3 lg:gap-4 items-center ${borderAccent} bg-slate-900/30 hover:bg-slate-800/40`}
    >
      <div className="lg:col-span-3 min-w-0">
        <p className="text-sm font-bold text-white font-mono truncate">{item.patient_ref}</p>
        <p className="text-xs text-slate-400 font-mono truncate mt-0.5">{item.case_id}</p>
      </div>
      <div className="lg:col-span-2 min-w-0 space-y-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs font-mono text-slate-200">rev {item.revision}</span>
          {summary?.pathway && (
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-sky-500/10 border border-sky-500/30 text-sky-300 truncate">{summary.pathway}</span>
          )}
          {summary?.holdReason && (
            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-300 truncate">{summary.holdReason}</span>
          )}
        </div>
        <p className="text-[11px] text-slate-500 truncate">{item.created_at}</p>
      </div>
      <div className="lg:col-span-5 min-w-0 space-y-1">
        <LiveCaseReadinessCell summary={summary} assessmentError={assessmentError} />
      </div>
      <div className="lg:col-span-2 flex lg:justify-end">
        <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-semibold bg-slate-800/70 text-slate-200 border-slate-700 group-hover:border-slate-500 whitespace-nowrap">
          Open Case <ArrowRight className="w-3.5 h-3.5" />
        </span>
      </div>
    </button>
  )
}

function LiveCaseQueueHeader({ loading, count, onRefresh }: { loading: boolean; count: number; onRefresh: () => void }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <div>
        <h1 className="text-xl font-bold font-display text-white">Case Queue</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          {loading ? 'Loading cases from backend…' : `${count} authorized case${count === 1 ? '' : 's'} loaded`}
        </p>
      </div>
      <button
        type="button" onClick={onRefresh} disabled={loading}
        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-xs font-semibold text-slate-200 hover:bg-slate-800 disabled:opacity-50"
      >
        <RefreshCw className="w-3.5 h-3.5" /> Refresh
      </button>
    </div>
  )
}

function LiveCaseTable({
  items, assessmentsByCaseId, assessmentErrorsByCaseId, onSelectCase,
}: {
  items: CaseListItem[]; assessmentsByCaseId: Record<string, CaseAssessment>
  assessmentErrorsByCaseId: Record<string, string>; onSelectCase: (caseId: string) => void
}) {
  return (
    <div className="rounded-xl border border-slate-800 overflow-hidden divide-y divide-slate-800/80">
      <div className="hidden lg:grid lg:grid-cols-12 gap-4 px-4 py-2 bg-slate-900/60 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
        <div className="col-span-3">Patient &amp; Case</div>
        <div className="col-span-2">Revision &amp; Pathway</div>
        <div className="col-span-5">Readiness, Blockers &amp; Next Action</div>
        <div className="col-span-2 text-right">Action</div>
      </div>
      {items.map(item => (
        <LiveCaseRow
          key={item.case_id} item={item} assessment={assessmentsByCaseId[item.case_id]}
          assessmentError={assessmentErrorsByCaseId[item.case_id]} onSelect={() => onSelectCase(item.case_id)}
        />
      ))}
    </div>
  )
}

export function LiveCaseQueueBoard({
  items, assessmentsByCaseId, assessmentErrorsByCaseId, loading, loadingMore, error, nextCursor,
  onSelectCase, onLoadMore, onRefresh,
}: {
  items: CaseListItem[]; assessmentsByCaseId: Record<string, CaseAssessment>
  assessmentErrorsByCaseId: Record<string, string>; loading: boolean; loadingMore: boolean
  error: string | null; nextCursor: string | null; onSelectCase: (caseId: string) => void
  onLoadMore: () => void; onRefresh: () => void
}) {
  return (
    <div className="flex-1 w-full overflow-y-auto p-6 bg-slate-950/30">
      <div className="max-w-7xl mx-auto space-y-4">
        <LiveCaseQueueHeader loading={loading} count={items.length} onRefresh={onRefresh} />
        {error && (
          <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 flex items-center justify-between gap-3 text-xs text-red-200">
            <span>{error}</span>
            <button type="button" onClick={onRefresh} className="px-2.5 py-1 rounded border border-red-400/40 bg-red-500/20 font-semibold hover:bg-red-500/30">
              Retry
            </button>
          </div>
        )}
        {!loading && items.length === 0 && !error ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900/30 p-8 text-center text-sm text-slate-400">
            No cases available in your authorized panel.
          </div>
        ) : items.length > 0 ? (
          <LiveCaseTable items={items} assessmentsByCaseId={assessmentsByCaseId} assessmentErrorsByCaseId={assessmentErrorsByCaseId} onSelectCase={onSelectCase} />
        ) : null}
        {nextCursor && !loading && (
          <div className="flex justify-center pt-2">
            <button
              type="button" onClick={onLoadMore} disabled={loading || loadingMore}
              className="px-4 py-2 rounded-lg border border-slate-700 bg-slate-900 text-xs font-semibold text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              {loadingMore ? 'Loading more…' : 'Load more'}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

export function LiveCaseQueueView({
  live, resetNonce, onCaseOpenChange,
}: {
  live: LiveShellSession; resetNonce?: number; onCaseOpenChange?: (open: boolean) => void
}) {
  const queue = useLiveCaseQueue(live)
  const discoveryCache = useDiscoveryCache(live)
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null)

  useEffect(() => {
    if (resetNonce) setSelectedCaseId(null)
  }, [resetNonce])

  const selectedItem = queue.items.find(item => item.case_id === selectedCaseId) ?? null

  useEffect(() => {
    onCaseOpenChange?.(selectedItem !== null)
  }, [selectedItem, onCaseOpenChange])

  if (selectedItem) {
    return (
      <LiveCaseWorkspace
        item={selectedItem}
        cachedAssessment={queue.assessmentsByCaseId[selectedItem.case_id] ?? null}
        live={live}
        discoveryCache={discoveryCache}
        onBack={() => setSelectedCaseId(null)}
      />
    )
  }

  return (
    <LiveCaseQueueBoard
      items={queue.items}
      assessmentsByCaseId={queue.assessmentsByCaseId}
      assessmentErrorsByCaseId={queue.assessmentErrorsByCaseId}
      loading={queue.loading}
      loadingMore={queue.loadingMore}
      error={queue.error}
      nextCursor={queue.nextCursor}
      onSelectCase={setSelectedCaseId}
      onLoadMore={() => void queue.loadMore()}
      onRefresh={() => void queue.refresh()}
    />
  )
}
