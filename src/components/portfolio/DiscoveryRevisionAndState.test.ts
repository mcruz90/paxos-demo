import { afterEach, describe, expect, it, vi } from 'vitest'
import type { CaseAttachment, CaseRecord, DiscoveryResults, FullTextResult } from '../../lib/wire'
import {
  createDiscoveryController,
  createInitialDiscoveryState,
  defaultUuid,
  discoveryCaseKey,
  type DiscoveryApiDeps,
  type DiscoveryState,
} from './caseDiscovery'

const CASE_A = '11111111-2222-4333-8444-555555555555'
const SHA_1 = 'a'.repeat(64)

const ITEM_A: FullTextResult = {
  availability: 'full_text',
  category: 'clinical_note',
  content_sha256: SHA_1,
  start: 0,
  end: 18,
  excerpt: 'Esomeprazole 20 mg',
  result_id: '33333333-4444-4555-8666-777777777777',
  source_id: 'epic-gi-consult',
  source_version_id: 'gi-note-v3',
  title: 'GI Consult Note',
}

const RESULTS_REV_2: DiscoveryResults = {
  query_id: '22222222-3333-4444-8555-666666666666',
  query: 'esomeprazole',
  revision: 2,
  items: [ITEM_A],
}

const ATTACHED_A: CaseAttachment = {
  attachment_id: '55555555-6666-4777-8888-999999999999',
  actor_id: 'dr.patel',
  attached_at: '2026-11-22T15:10:00Z',
  item: ITEM_A,
  role: 'patient_evidence',
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function makeDeps(overrides: Partial<DiscoveryApiDeps> = {}): DiscoveryApiDeps {
  return {
    searchCaseDiscovery: vi.fn(async () => RESULTS_REV_2),
    listCaseAttachments: vi.fn(async () => []),
    attachDiscoveryResult: vi.fn(async () => ATTACHED_A),
    removeCaseAttachment: vi.fn(async () => ATTACHED_A),
    ...overrides,
  }
}

describe('FE-04 monotonic revision and staleQuery preservation', () => {
  it('preserves newer revision and sets staleQuery when an older search resolves late', async () => {
    const searchDef = deferred<DiscoveryResults>()
    const ctrl = createDiscoveryController({
      patientRef: 'PT-4201',
      caseId: CASE_A,
      initialRevision: 2,
      api: makeDeps({ searchCaseDiscovery: vi.fn(() => searchDef.promise) }),
    })

    const pending = ctrl.search('esomeprazole')
    ctrl.setRevision(3)
    expect(ctrl.getState().revision).toBe(3)

    searchDef.resolve({ ...RESULTS_REV_2, revision: 2 })
    await pending

    expect(ctrl.getState().revision).toBe(3)
    expect(ctrl.getState().staleQuery).toBe(true)
    expect(ctrl.getState().isSearching).toBe(false)
  })
})

describe('FE-04 resolveRevision and setRevision monotonicity', () => {
  it('does not roll back revision if getCaseRecord or setRevision delivers an older revision', async () => {
    const recordDef = deferred<CaseRecord>()
    const searchMock = vi.fn<DiscoveryApiDeps['searchCaseDiscovery']>(async () => ({ ...RESULTS_REV_2, revision: 2 }))
    const ctrl = createDiscoveryController({
      patientRef: 'PT-4201',
      caseId: CASE_A,
      initialRevision: null,
      api: makeDeps({
        getCaseRecord: vi.fn(() => recordDef.promise),
        searchCaseDiscovery: searchMock,
      }),
    })

    const pending = ctrl.search('esomeprazole')
    ctrl.setRevision(3)
    recordDef.resolve({ case_id: CASE_A, patient_ref: 'PT-4201', revision: 2, tenant_id: 'demo' })
    await pending

    expect(searchMock.mock.calls[0]?.[2].expected_revision).toBe(3)
    expect(ctrl.getState().revision).toBe(3)
    expect(ctrl.getState().staleQuery).toBe(true)

    ctrl.setRevision(2)
    expect(ctrl.getState().revision).toBe(3)
  })
})

describe('FE-G01 keyed snapshots and FE-G04 initial discovery state factory', () => {
  it('creates isolated initial state via createInitialDiscoveryState', () => {
    const a = createInitialDiscoveryState(discoveryCaseKey('PT-4201', CASE_A), 2)
    const b = createInitialDiscoveryState()
    expect(a.caseKey).toBe(`PT-4201:${CASE_A}`)
    expect(a.revision).toBe(2)
    expect(b.caseKey).toBe('')
    expect(b.revision).toBeNull()
    expect(a.attachments).not.toBe(b.attachments)
  })

  it('stamps patientRef:caseId caseKey on initial state and every emitted reply snapshot', async () => {
    const snapshots: DiscoveryState[] = []
    const ctrl = createDiscoveryController({
      patientRef: 'PT-4201',
      caseId: CASE_A,
      initialRevision: 2,
      api: makeDeps(),
      onChange: s => snapshots.push(s),
    })

    expect(ctrl.getState().caseKey).toBe(`PT-4201:${CASE_A}`)
    await ctrl.loadAttachments()
    await ctrl.search('esomeprazole')
    await ctrl.attach(ITEM_A)
    await ctrl.remove(ATTACHED_A)

    expect(snapshots.length).toBeGreaterThanOrEqual(4)
    expect(snapshots.every(s => s.caseKey === `PT-4201:${CASE_A}`)).toBe(true)
  })
})

describe('B1 review fix 5: RFC 4122 v4 fallback when crypto.randomUUID is absent', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('generates distinct RFC 4122 v4 UUIDs via crypto.getRandomValues and enforces version/variant bits', () => {
    const realGetRandomValues = globalThis.crypto.getRandomValues.bind(globalThis.crypto)
    vi.stubGlobal('crypto', { getRandomValues: realGetRandomValues })

    const id1 = defaultUuid()
    const id2 = defaultUuid()
    const v4Re = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
    expect(id1).toMatch(v4Re)
    expect(id2).toMatch(v4Re)
    expect(id1).not.toBe('00000000-0000-4000-8000-000000000000')
    expect(id1).not.toBe(id2)

    vi.stubGlobal('crypto', { getRandomValues: (buf: Uint8Array) => buf.fill(0x00) })
    expect(defaultUuid()).toBe('00000000-0000-4000-8000-000000000000')

    vi.stubGlobal('crypto', { getRandomValues: (buf: Uint8Array) => buf.fill(0xff) })
    expect(defaultUuid()).toBe('ffffffff-ffff-4fff-bfff-ffffffffffff')
  })

  it('issues distinct v4 request_ids from createDiscoveryController when randomUUID is absent', async () => {
    const realGetRandomValues = globalThis.crypto.getRandomValues.bind(globalThis.crypto)
    vi.stubGlobal('crypto', { getRandomValues: realGetRandomValues })
    const searchMock = vi.fn<DiscoveryApiDeps['searchCaseDiscovery']>(async () => RESULTS_REV_2)
    const ctrl = createDiscoveryController({
      patientRef: 'PT-4201', caseId: CASE_A, initialRevision: 2,
      api: makeDeps({ searchCaseDiscovery: searchMock }),
    })

    await ctrl.search('esomeprazole')
    await ctrl.search('pantoprazole')
    const req1 = searchMock.mock.calls[0]?.[2].request_id
    const req2 = searchMock.mock.calls[1]?.[2].request_id
    expect(req1).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    expect(req2).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    expect(req1).not.toBe(req2)
  })
})
