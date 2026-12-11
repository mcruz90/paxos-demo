import { describe, expect, it } from 'vitest'
import { PACK_PROVENANCE } from './libraryData'
import { ARTIFACT_TODAY } from './versioning'

describe('PACK_PROVENANCE', () => {
  it('dates livdelzi_cigna_hepatology.json synthesis to Nov 3, 2026 (matching Livdelzi PA filing)', () => {
    const livdelzi = PACK_PROVENANCE['livdelzi_cigna_hepatology.json']
    expect(livdelzi).toBeDefined()
    expect(livdelzi.status).toBe('synthesized')
    expect(livdelzi.detail).toContain('Nov 3, 2026')
    expect(livdelzi.detail).not.toContain('Jun ')
  })

  it('keeps all provenance entries free of stale Jun 2026 dates and on or before ARTIFACT_TODAY', () => {
    const todayMs = Date.parse(ARTIFACT_TODAY)
    expect(Number.isNaN(todayMs)).toBe(false)
    for (const entry of Object.values(PACK_PROVENANCE)) {
      expect(entry.detail).not.toMatch(/\bJun\s+\d{1,2},\s*2026\b/)
      const dateMatch = entry.detail.match(/([A-Z][a-z]{2}\s+\d{1,2},\s*\d{4})/)
      if (dateMatch) {
        const entryMs = Date.parse(dateMatch[1])
        expect(Number.isNaN(entryMs)).toBe(false)
        expect(entryMs).toBeLessThanOrEqual(todayMs)
      }
    }
  })
})
