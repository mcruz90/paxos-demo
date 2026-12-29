import { describe, expect, it } from 'vitest'
import { normalizeDateToIso } from '../data/parityDates'
import { scenarios } from '../data/scenarios'
import { PACK_DRIFT, PACK_PROVENANCE, PACK_REGISTRY_HISTORY } from './libraryData'
import { ARTIFACT_TODAY } from './versioning'

const STALE_JUNE_2026 = /\bJun(?:e)?\b[^|]*\b2026\b/i
const utcMs = (raw: string) => Date.parse(`${normalizeDateToIso(raw)}T00:00:00Z`)

describe('libraryData date stamps (NC-139)', () => {
  it('re-anchors PACK_REGISTRY_HISTORY v1 to December 2026', () => {
    expect(PACK_REGISTRY_HISTORY).toHaveLength(1)
    expect(PACK_REGISTRY_HISTORY[0].version).toBe(1)
    expect(PACK_REGISTRY_HISTORY[0].timestamp).toBe('Dec 1, 2026')
    expect(utcMs(PACK_REGISTRY_HISTORY[0].timestamp)).toBeGreaterThanOrEqual(utcMs('2026-12-01'))
    expect(utcMs(PACK_REGISTRY_HISTORY[0].timestamp)).toBeLessThanOrEqual(utcMs(ARTIFACT_TODAY))
  })

  it('re-anchors PACK_DRIFT detected date to December 2026 after the pediatric response and registry v1', () => {
    const esomeDrift = PACK_DRIFT.find(d => d.pack === 'esomeprazole_uhc_pediatric.json')
    expect(esomeDrift).toBeDefined()
    expect(esomeDrift!.detected).toBe('Dec 16, 2026')

    const driftMs = utcMs(esomeDrift!.detected)
    const registryMs = utcMs(PACK_REGISTRY_HISTORY[0].timestamp)
    const responseDate = scenarios['pediatric-esomeprazole'].timeline?.find(e => e.label === 'Payer Response')?.date
    expect(responseDate).toBeTruthy()
    expect(driftMs).toBeGreaterThan(utcMs(responseDate!))
    expect(driftMs).toBeGreaterThan(registryMs)
    expect(driftMs).toBeLessThanOrEqual(utcMs(ARTIFACT_TODAY))
  })

  it('aligns Livdelzi synthesized-on-demand provenance with the Livdelzi PA filing date', () => {
    const livdelziProv = PACK_PROVENANCE['livdelzi_cigna_hepatology.json']
    expect(livdelziProv).toBeDefined()
    expect(livdelziProv.detail).toBe('synthesized on demand · Nov 3, 2026')

    const filedDate = scenarios['gilead-livdelzi'].timeline?.find(e => e.label === 'PA Filed')?.date
    expect(filedDate).toBeTruthy()
    const provDate = livdelziProv.detail.split('·')[1]?.trim()
    expect(provDate).toBeTruthy()
    expect(normalizeDateToIso(provDate!)).toBe(normalizeDateToIso(filedDate!))
  })

  it('leaves no stale June 2026 stamps in PACK_REGISTRY_HISTORY, PACK_DRIFT, or PACK_PROVENANCE', () => {
    const serialized = JSON.stringify({
      history: PACK_REGISTRY_HISTORY.map(v => v.timestamp),
      drift: PACK_DRIFT.map(d => d.detected),
      provenance: Object.values(PACK_PROVENANCE).map(p => p.detail),
    })
    expect(serialized).not.toMatch(STALE_JUNE_2026)
  })
})
