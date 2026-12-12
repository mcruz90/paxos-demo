import { RotateCcw } from 'lucide-react'
import { dimFails, type Experiment, type VersionMeta } from './versioningModel'

const VERDICT_CLS: Record<Experiment['verdict'], string> = {
  promoted: 'text-emerald-300 bg-emerald-500/10 border-emerald-500/20',
  blocked: 'text-red-300 bg-red-500/10 border-red-500/20',
  discarded: 'text-slate-400 bg-slate-700/40 border-slate-600/30',
}

function ProductionHistoryList({ title, versions, latestVersion, editing, onRevert }: {
  title: string; versions: VersionMeta[]; latestVersion: number; editing: boolean; onRevert: (v: number) => void
}) {
  return (
    <div>
      <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">Production History · {title}</p>
      <div className="space-y-3">
        {[...versions].reverse().map(v => {
          const isCurrent = v.version === latestVersion
          return (
            <div key={v.version} className="flex gap-3">
              <div className="flex flex-col items-center shrink-0">
                <div className={`w-2.5 h-2.5 rounded-full mt-1 ${isCurrent ? 'bg-emerald-400' : 'bg-slate-600'}`} />
                {v.version > 1 && <div className="w-px flex-1 bg-slate-700 my-1" />}
              </div>
              <div className="flex-1 min-w-0 pb-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-mono text-slate-300">v{v.version}</span>
                  {isCurrent && <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-300 border border-emerald-500/20">live</span>}
                  <span className="text-xs text-slate-200 font-medium">{v.note}</span>
                </div>
                <p className="text-[11px] text-slate-500 mt-0.5">{v.actor} · {v.timestamp}</p>
                <div className="font-mono text-[11px] mt-1.5 space-y-0.5">
                  {v.deltas.map((d, i) => <p key={i} className={d.startsWith('+') ? 'text-emerald-300/90' : d.startsWith('–') ? 'text-red-300/90' : d.startsWith('~') ? 'text-sky-300/90' : 'text-slate-500'}>{d}</p>)}
                </div>
                {!isCurrent && !editing && <button onClick={() => onRevert(v.version)} className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-white mt-1.5"><RotateCcw className="w-3 h-3" />Revert to v{v.version}</button>}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function ExperimentLogList({ experiments }: { experiments: Experiment[] }) {
  return (
    <div className="pt-4 border-t border-slate-700/50">
      <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide mb-3">Experiment Log <span className="text-slate-600 normal-case font-normal">· sandbox runs (not all reach production)</span></p>
      {experiments.length === 0 ? (
        <p className="text-xs text-slate-600">No sandbox experiments yet.</p>
      ) : (
        <div className="space-y-2.5">
          {[...experiments].reverse().map(ex => {
            const failed = ex.results.filter(r => dimFails(r))
            return (
              <div key={ex.id} className="px-3.5 py-2.5 bg-slate-900/40 border border-slate-700/50 rounded-lg">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-[11px] font-mono text-slate-400">{ex.id}</span>
                  <span className={`text-[10px] px-1.5 py-0.5 rounded-full border ${VERDICT_CLS[ex.verdict]}`}>{ex.verdict}</span>
                  <span className="text-xs text-slate-300">{ex.note}</span>
                  <span className="text-[11px] text-slate-600 ml-auto">{ex.timestamp}</span>
                </div>
                {ex.verdict === 'blocked' && failed.length > 0 && (
                  <p className="text-[11px] text-red-300/90 mt-1 font-mono">
                    blocked by: {failed.map(f => `${f.dim} ${f.base}%→${f.candidate}% (min ${f.threshold}%)`).join(' · ')}
                  </p>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

export function VersionHistoryPanel({ title, versions, latestVersion, editing, onRevert, experiments = [] }: {
  title: string; versions: VersionMeta[]; latestVersion: number; editing: boolean; onRevert: (v: number) => void; experiments?: Experiment[]
}) {
  return (
    <div className="bg-slate-800/40 border border-slate-700/60 rounded-xl p-5 space-y-5">
      <ProductionHistoryList title={title} versions={versions} latestVersion={latestVersion} editing={editing} onRevert={onRevert} />
      <ExperimentLogList experiments={experiments} />
    </div>
  )
}
