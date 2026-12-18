import { Gauge } from 'lucide-react'
import { DEFAULT_EVAL_SNAPSHOT, NOT_IN_SNAPSHOT, type EvalSnapshot, type StageCost } from '../../data/evalSnapshot'
import { DecisionStatusBadge, SectionStateBadge } from './SnapshotBadges'

function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms)) return '—'
  return `${ms.toFixed(1)} ms`
}

function formatCost(stage: StageCost): string {
  if (stage.cost_usd === null || stage.cost_usd === undefined || !Number.isFinite(stage.cost_usd)) return '—'
  return `$${stage.cost_usd.toFixed(4)}`
}

export function RuntimeSnapshotCard({ snapshot = DEFAULT_EVAL_SNAPSHOT }: { snapshot?: EvalSnapshot | null }) {
  const runtime = snapshot?.runtime

  return (
    <div className="rounded-xl border border-slate-700/60 bg-slate-800/40 p-5 space-y-3">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 min-w-0">
          <Gauge className="w-4 h-4 text-emerald-400 shrink-0" />
          <h3 className="text-sm font-semibold text-white">Runtime · Stage Timing, Tokens &amp; Cost</h3>
          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-mono border border-slate-600/60 bg-slate-900/60 text-slate-300">
            Example
          </span>
        </div>
        <div className="flex items-center gap-1.5 flex-wrap">
          <SectionStateBadge state={runtime?.state ?? 'not_built'} />
          <DecisionStatusBadge decision={runtime?.decision} />
        </div>
      </div>

      {!runtime || runtime.stages.length === 0 ? (
        <p className="text-xs font-mono text-amber-300">{NOT_IN_SNAPSHOT}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-slate-700/60 text-slate-400">
                <th className="text-left py-2 pr-3 font-medium">Family / Target</th>
                <th className="text-right py-2 px-2 font-medium">Calls</th>
                <th className="text-right py-2 px-2 font-medium">p50</th>
                <th className="text-right py-2 px-2 font-medium">p95</th>
                <th className="text-left py-2 px-2 font-medium">Pricing</th>
                <th className="text-right py-2 pl-2 font-medium">Cost (USD)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {runtime.stages.map(st => (
                <tr key={`${st.family}:${st.stage}:${st.target}:${st.run_id}`}>
                  <td className="py-1.5 pr-3 font-mono text-slate-200">
                    {st.family} · {st.target || st.stage}
                  </td>
                  <td className="py-1.5 px-2 text-right font-mono text-slate-300">{st.calls ?? '—'}</td>
                  <td className="py-1.5 px-2 text-right font-mono text-slate-300">{formatMs(st.ms.p50)}</td>
                  <td className="py-1.5 px-2 text-right font-mono text-slate-300">{formatMs(st.ms.p95)}</td>
                  <td className="py-1.5 px-2 font-mono text-slate-400">{st.pricing}</td>
                  <td className="py-1.5 pl-2 text-right font-mono text-slate-300">{formatCost(st)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
