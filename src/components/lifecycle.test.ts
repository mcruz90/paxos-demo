import { describe, it, expect } from 'vitest'
import { computeSkeletonDeltas, LIFECYCLE_SKELETON_V1, type LifecycleStage } from './LifecycleSkeleton'
import { groupStagesIntoPhases, swapStages } from './lifecycleSkeletonData'

const clone = (): typeof LIFECYCLE_SKELETON_V1 => JSON.parse(JSON.stringify(LIFECYCLE_SKELETON_V1))

describe('computeSkeletonDeltas', () => {
  it('reports no changes for an identical skeleton', () => {
    expect(computeSkeletonDeltas(LIFECYCLE_SKELETON_V1, clone())).toEqual(['No changes'])
  })

  it('detects an inserted stage', () => {
    const next = clone()
    const newStage: LifecycleStage = { key: 'x', name: 'Reauthorization', node: 'Routing', role: '', gates: [], fields: [] }
    next.stages.push(newStage)
    const deltas = computeSkeletonDeltas(LIFECYCLE_SKELETON_V1, next)
    expect(deltas).toContain('+ stage: "Reauthorization"')
  })

  it('detects an edited stage (gate added) as a change', () => {
    const next = clone()
    next.stages[0] = { ...next.stages[0], gates: [...next.stages[0].gates, 'New gate'] }
    const deltas = computeSkeletonDeltas(LIFECYCLE_SKELETON_V1, next)
    expect(deltas[0]).not.toBe('No changes')
    expect(deltas.length).toBeGreaterThan(0)
  })

  it('seeds the full lifecycle (intake through appeal)', () => {
    const keys = LIFECYCLE_SKELETON_V1.stages.map(s => s.key)
    expect(keys).toContain('intake')
    expect(keys).toContain('determination')
    expect(keys).toContain('appeal')
  })
})

describe('swapStages', () => {
  const stages = LIFECYCLE_SKELETON_V1.stages

  it('swaps adjacent stages forward and backward without mutating input', () => {
    const origKeys = stages.map(s => s.key)
    const forward = swapStages(stages, 1, 1)
    expect(forward[1].key).toBe(stages[2].key)
    expect(forward[2].key).toBe(stages[1].key)
    expect(stages.map(s => s.key)).toEqual(origKeys)

    const backward = swapStages(stages, 2, -1)
    expect(backward[1].key).toBe(stages[2].key)
    expect(backward[2].key).toBe(stages[1].key)
  })

  it('returns the exact same array reference when moving out of bounds', () => {
    expect(swapStages(stages, 0, -1)).toBe(stages)
    expect(swapStages(stages, stages.length - 1, 1)).toBe(stages)
  })
})

describe('groupStagesIntoPhases', () => {
  const mkStage = (key: string, name: string): LifecycleStage => ({
    key, name, node: 'Intake', role: '', gates: [], fields: [],
  })

  it('groups LIFECYCLE_SKELETON_V1 into 4 phases of 2 stages each', () => {
    const phases = groupStagesIntoPhases(LIFECYCLE_SKELETON_V1.stages)
    expect(phases.map(p => p.label)).toEqual([
      'Establish need', 'Build the case', 'Validate & submit', 'Resolve',
    ])
    expect(phases.every(p => p.stages.length === 2)).toBe(true)
  })

  it('splits non-consecutive stages that share a phase key', () => {
    const phases = groupStagesIntoPhases([
      mkStage('intake', 'Order Intake'),
      mkStage('appeal', 'Appeal'),
      mkStage('coverage', 'Coverage Discovery'),
    ])
    expect(phases.map(p => [p.label, p.stages.map(s => s.key)])).toEqual([
      ['Establish need', ['intake']],
      ['Resolve', ['appeal']],
      ['Establish need', ['coverage']],
    ])
  })

  it('keeps unmapped stages as standalone groups even when consecutive names match', () => {
    const phases = groupStagesIntoPhases([
      mkStage('custom_a', 'Custom Step'),
      mkStage('custom_b', 'Custom Step'),
    ])
    expect(phases).toHaveLength(2)
    expect(phases[0].label).toBe('Custom Step')
    expect(phases[1].label).toBe('Custom Step')
    expect(phases[0].stages.map(s => s.key)).toEqual(['custom_a'])
    expect(phases[1].stages.map(s => s.key)).toEqual(['custom_b'])
  })
})
