import { useEffect, useRef } from 'react'
import { BookmarkPlus, FileText } from 'lucide-react'
import { type CaseAssessment } from '../../lib/wire'
import { type ScenarioConfig } from '../../types'
import { describeAssessmentCitation } from './assessmentEvidence'
import { presentationForSource } from './documentKindPresentation'

// One evidence citation rendered as a document excerpt: kind letterhead +
// source/page + the quoted span framed like a page cut-out that lights when
// selected. Honest "Excerpt" framing — this is the cited span, not the full
// document (full source-document bodies are a follow-on, see the O1 unit).
function DocumentExcerpt({
  source,
  page,
  text,
  isHighlighted,
}: {
  source: string
  page: string
  text: string
  isHighlighted: boolean
}) {
  const { label, Icon, tone, chip } = presentationForSource(source)

  return (
    <span className="block space-y-2">
      <span className="flex items-center gap-1.5">
        <Icon className={`w-3.5 h-3.5 shrink-0 ${tone}`} />
        <span className={`text-[9px] font-semibold uppercase tracking-wide px-1.5 py-0.5 rounded border ${chip}`}>
          {label}
        </span>
        <span className="text-[10px] text-slate-500 font-mono truncate">{source}</span>
        <span className="text-[10px] text-slate-600 ml-auto shrink-0">{page}</span>
      </span>

      {/* Page cut-out: the cited span in situ. Lights on selection to mirror
          the workspace criterion the reviewer is standing on. */}
      <span className={[
        'block rounded-md border-l-2 pl-3 pr-2 py-2 transition-colors',
        isHighlighted
          ? 'bg-emerald-500/15 border-emerald-500 text-slate-100'
          : 'bg-slate-950/40 border-slate-700 text-slate-400',
      ].join(' ')}>
        <span className="block text-[9px] uppercase tracking-wider text-slate-500 mb-1 select-none">Cited excerpt</span>
        <span className="block text-xs italic leading-relaxed">&ldquo;{text}&rdquo;</span>
      </span>
    </span>
  )
}

function WiredAssessmentCitations({
  assessment,
  highlightedIndex,
  onSelectIndex,
}: {
  assessment: CaseAssessment
  highlightedIndex: number | null
  onSelectIndex: (idx: number | null) => void
}) {
  return (
    <>
      {assessment.findings.map((row, idx) => {
        const isHighlighted = highlightedIndex === idx
        return (
          <button
            key={row.criterion_id}
            type="button"
            data-cite-index={idx}
            aria-pressed={isHighlighted}
            onClick={() => onSelectIndex(isHighlighted ? null : idx)}
            className={[
              'w-full block rounded-xl border p-3 transition-all cursor-pointer text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400',
              isHighlighted
                ? 'bg-emerald-500/10 border-emerald-500/40 ring-1 ring-emerald-500/30'
                : 'bg-slate-800/20 border-slate-800 hover:border-slate-700/60',
            ].join(' ')}
          >
            <span className="flex items-start gap-1.5 mb-2">
              <span className={`text-[11px] font-bold mt-0.5 shrink-0 ${isHighlighted ? 'text-emerald-400' : 'text-slate-500'}`}>{idx + 1}</span>
              <span className={`text-xs font-mono font-semibold leading-tight ${isHighlighted ? 'text-white' : 'text-slate-300'}`}>{row.criterion_id}</span>
            </span>
            {row.evidence.length === 0 ? (
              <span className="block text-xs text-slate-500 italic pl-3">No backend citation on file</span>
            ) : (
              <span className="block space-y-2">
                {row.evidence.map((cite, cIdx) => {
                  const d = describeAssessmentCitation(cite, row)
                  return (
                    <span key={cIdx} className="block rounded-md border-l-2 border-slate-700 bg-slate-950/50 pl-3 pr-2 py-2 text-xs">
                      <span className="block text-[10px] font-mono text-slate-400">{d.locationLabel} · {d.roleLabel}</span>
                      <span className={`block mt-1 ${d.isLocationOnly ? 'text-amber-300 italic' : 'text-slate-200'}`}>
                        {d.isLocationOnly ? `location only (${d.locationLabel}) — no text` : `"${d.excerptText}"`}
                      </span>
                    </span>
                  )
                })}
              </span>
            )}
          </button>
        )
      })}
    </>
  )
}

// Right pane: citation excerpts on file for each criterion, synced with the
// hovered/selected criterion in the workspace.
export function CitationPane({
  scenario,
  highlightedIndex,
  onSelectIndex,
  compactHeader = false,
  assessment,
}: {
  scenario?: ScenarioConfig
  highlightedIndex: number | null
  onSelectIndex: (idx: number | null) => void
  compactHeader?: boolean
  assessment?: CaseAssessment | null
}) {
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (highlightedIndex !== null && containerRef.current) {
      const activeEl = containerRef.current.querySelector(`[data-cite-index="${highlightedIndex}"]`)
      if (activeEl) {
        activeEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
      }
    }
  }, [highlightedIndex])

  return (
    <div className="w-full h-full bg-slate-900/20 flex flex-col overflow-hidden">
      {!compactHeader && (
        <div className="px-4 py-3.5 border-b border-slate-800 bg-slate-800/40 shrink-0">
          <div className="flex items-center gap-2">
            <BookmarkPlus className="w-4 h-4 text-emerald-400 shrink-0" />
            <h3 className="text-sm font-semibold text-slate-200">Citation Ground Truth</h3>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">Excerpts on file</p>
        </div>
      )}

      <div ref={containerRef} className="flex-1 overflow-y-auto p-4 space-y-3">
        {assessment ? (
          <WiredAssessmentCitations assessment={assessment} highlightedIndex={highlightedIndex} onSelectIndex={onSelectIndex} />
        ) : scenario ? scenario.criteriaResults.map((cr, idx) => {
          const cite = scenario.citations[cr.rule.label]
          const isHighlighted = highlightedIndex === idx

          return (
            <button
              key={idx}
              type="button"
              data-cite-index={idx}
              aria-pressed={isHighlighted}
              onClick={() => onSelectIndex(isHighlighted ? null : idx)}
              className={[
                'w-full block rounded-xl border p-3 transition-all cursor-pointer text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400',
                isHighlighted
                  ? 'bg-emerald-500/10 border-emerald-500/40 ring-1 ring-emerald-500/30'
                  : 'bg-slate-800/20 border-slate-800 hover:border-slate-700/60',
              ].join(' ')}
            >
              <span className="flex items-start gap-1.5 mb-2">
                <span className={`text-[11px] font-bold mt-0.5 shrink-0 transition-colors ${isHighlighted ? 'text-emerald-400' : 'text-slate-500'}`}>
                  {idx + 1}
                </span>
                <span className={`text-xs font-semibold leading-tight transition-colors ${isHighlighted ? 'text-white' : 'text-slate-300'}`}>
                  {cr.rule.label}
                </span>
              </span>

              {cr.status === 'conflict' && cr.conflictSources ? (
                <span className="block bg-red-500/10 border border-red-500/20 rounded-lg p-2.5 space-y-2.5">
                  <span className="block text-[10px] font-bold text-red-400 uppercase tracking-wide">🚨 EHR Contradiction</span>
                  <span className="block space-y-2 divide-y divide-red-500/10">
                    {cr.conflictSources.map((cs, sIdx) => (
                      <span key={sIdx} className="block pt-2 first:pt-0">
                        <span className="flex items-center gap-1 text-[9px] font-semibold text-slate-400 uppercase">
                          <FileText className="w-2.5 h-2.5" />
                          <span>{cs.source}</span>
                        </span>
                        <span className="block text-[11px] text-slate-200 italic mt-0.5 leading-normal">
                          &ldquo;{cs.claim}&rdquo;
                        </span>
                      </span>
                    ))}
                  </span>
                </span>
              ) : cite ? (
                <DocumentExcerpt
                  source={cite.source}
                  page={cite.page}
                  text={cite.text}
                  isHighlighted={isHighlighted}
                />
              ) : (
                <span className="block text-xs text-slate-500 italic pl-3 leading-relaxed">
                  No excerpt on file for this criterion
                </span>
              )}
            </button>
          )
        }) : null}
      </div>
    </div>
  )
}
