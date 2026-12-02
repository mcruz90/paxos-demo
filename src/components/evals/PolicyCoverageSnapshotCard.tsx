import { AlertTriangle, FileCheck2 } from 'lucide-react'
import { DEFAULT_EVAL_SNAPSHOT, NOT_IN_SNAPSHOT, type EvalSnapshot } from '../../data/evalSnapshot'
import { evaluatePolicyCoverageAge, formatPolicyCoverageSourceLine } from '../../data/policyCoverageAge'
import { DecisionStatusBadge, SectionStateBadge } from './SnapshotBadges'

function CoverageCountsGrid({ counts }: { counts: NonNullable<EvalSnapshot['policy_coverage']['counts']> }) {
  const payers = Object.entries(counts.by_payer)
  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-2 md:grid-cols-3 gap-2 text-xs">
        <div className="rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 text-slate-300">
          Templates on file: <span className="font-mono font-semibold text-white">{counts.source_on_file}</span>
        </div>
        <div className="rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 text-slate-300">
          Not on file (not counted): <span className="font-mono font-semibold text-white">{counts.not_on_file}</span>
        </div>
        <div className="rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 text-slate-300">
          Payers / Pathways:{' '}
          <span className="font-mono font-semibold text-white">
            {counts.payers} / {counts.pathways}
          </span>
        </div>
        <div className="rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 text-slate-300">
          Drugs (with RxCUI):{' '}
          <span className="font-mono font-semibold text-white">
            {counts.drugs} ({counts.drugs_with_rxcui})
          </span>
        </div>
        <div className="rounded-lg border border-slate-700/60 bg-slate-900/50 px-3 py-2 text-slate-300 md:col-span-2">
          Drug-template pairs: <span className="font-mono font-semibold text-white">{counts.drug_template_pairs}</span>
        </div>
      </div>
      {payers.length > 0 && (
        <div className="flex flex-wrap gap-1.5 text-[11px] font-mono text-slate-400">
          {payers.map(([payer, count]) => (
            <span key={payer} className="px-2 py-0.5 rounded border border-slate-700/60 bg-slate-900/40">
              {payer}: {String(count)}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export function PolicyCoverageSnapshotCard({
  snapshot = DEFAULT_EVAL_SNAPSHOT,
  asOfDate = new Date(),
}: {
  snapshot?: EvalSnapshot | null
  asOfDate?: string | Date
}) {
  const coverage = snapshot?.policy_coverage
  const age = evaluatePolicyCoverageAge(coverage, asOfDate)
  const sourceLine = coverage?.state === 'defined'
    ? formatPolicyCoverageSourceLine(coverage.source_snapshot.snapshot_date)
    : null

  return (
    <div className="rounded-xl border border-slate-700/60 bg-slate-800/40 p-5 space-y-3">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <FileCheck2 className="w-4 h-4 text-emerald-400 shrink-0" />
          <h3 className="text-sm font-semibold text-white">Policy Coverage · Template &amp; Source Snapshot</h3>
          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-mono border border-slate-600/60 bg-slate-900/60 text-slate-300">
            Example
          </span>
        </div>
        <div className="flex items-center gap-1.5 flex-wrap">
          <SectionStateBadge state={coverage?.state ?? 'not_built'} />
          <DecisionStatusBadge decision={coverage?.decision} />
        </div>
      </div>

      {!coverage ? (
        <p className="text-xs font-mono text-amber-300">{NOT_IN_SNAPSHOT}</p>
      ) : (
        <div className="space-y-3">
          {sourceLine && (
            <p className="text-xs text-slate-300">
              {sourceLine}
              {coverage.source_snapshot.accepted_run ? (
                <span className="ml-2 font-mono text-[11px] text-slate-400">
                  ({coverage.source_snapshot.accepted_run})
                </span>
              ) : null}
            </p>
          )}

          {age.banner && (
            <div
              role="alert"
              className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                age.status === 'out_of_date' || age.status === 'future_date'
                  ? 'border-rose-500/40 bg-rose-500/10 text-rose-200'
                  : 'border-amber-500/40 bg-amber-500/10 text-amber-200'
              }`}
            >
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{age.banner}</span>
            </div>
          )}

          {coverage.state === 'defined' && age.showCountsAsCurrent && coverage.counts && (
            <CoverageCountsGrid counts={coverage.counts} />
          )}

          {coverage.not_on_file.length > 0 && (
            <div className="rounded-lg border border-amber-500/30 bg-slate-900/50 p-3 space-y-1.5">
              <p className="text-xs font-medium text-amber-200">
                Not on file (not counted in coverage totals): {coverage.not_on_file.length}
              </p>
              <ul className="space-y-1 text-[11px] text-slate-300">
                {coverage.not_on_file.map(item => (
                  <li key={item.key} className="font-mono">
                    <span className="text-white">{item.key}</span> — <span className="font-sans text-slate-400">{item.why}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {coverage.not_built.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
              {coverage.not_built.map(item => (
                <div key={item.id} className="rounded-lg border border-slate-700/60 bg-slate-900/40 p-3 space-y-1">
                  <p className="text-xs font-medium text-slate-200">{item.name}</p>
                  <p className="text-[11px] text-slate-400 leading-relaxed">{item.why}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
