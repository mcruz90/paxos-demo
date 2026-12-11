import { ApiError, type RequestOpts } from '../../lib/api'
import type { CaseAttachment, DiscoveryItem, DiscoveryResults } from '../../lib/wire'
import { sliceByCodePoints } from './assessmentEvidence'

export interface InspectedDiscoverySpan {
  isMetadataOnly: boolean
  statusText: string
  before: string
  highlight: string
  after: string
  excerpt: string | null
  start: number | null
  end: number | null
  contentSha256: string
}

export interface DiscoveryState {
  caseKey: string
  revision: number | null
  results: DiscoveryResults | null
  attachments: CaseAttachment[]
  attachmentsError: string | null
  discoveryError: string | null
  actionError: string | null
  isSearching: boolean
  isLoadingAttachments: boolean
  busyActionKey: string | null
  inspectedItem: DiscoveryItem | null
  staleQuery: boolean
}

export interface DiscoveryApiDeps {
  getCaseRecord?: (patientRef: string, caseId: string, opts?: RequestOpts) => Promise<import('../../lib/wire').CaseRecord>
  searchCaseDiscovery: (
    patientRef: string,
    caseId: string,
    body: { expected_revision: number; query: string; request_id?: string },
    opts?: RequestOpts,
  ) => Promise<DiscoveryResults>
  listCaseAttachments: (patientRef: string, caseId: string, opts?: RequestOpts) => Promise<CaseAttachment[]>
  attachDiscoveryResult: (
    patientRef: string,
    caseId: string,
    body: { expected_revision: number; request_id: string; result_id: string },
    opts?: RequestOpts,
  ) => Promise<CaseAttachment>
  removeCaseAttachment: (
    patientRef: string,
    caseId: string,
    attachmentId: string,
    body: { expected_revision: number; request_id: string },
    opts?: RequestOpts,
  ) => Promise<CaseAttachment>
}

const STALE_CASE_MESSAGE = 'the case changed: reload'
const IDEMPOTENCY_CONFLICT_MESSAGE =
  'Same request was sent with different details — the action was not applied.'

export function discoveryCaseKey(patientRef: string, caseId: string): string {
  return `${patientRef}:${caseId}`
}

export function defaultUuid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    const bytes = crypto.getRandomValues(new Uint8Array(16))
    bytes[6] = (bytes[6] & 0x0f) | 0x40
    bytes[8] = (bytes[8] & 0x3f) | 0x80
    const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
  }
  throw new Error('Web Crypto API unavailable for request ID generation')
}

export function createInitialDiscoveryState(
  caseKey = '',
  initialRevision: number | null = null,
): DiscoveryState {
  return {
    caseKey,
    revision: initialRevision,
    results: null,
    attachments: [],
    attachmentsError: null,
    discoveryError: null,
    actionError: null,
    isSearching: false,
    isLoadingAttachments: false,
    busyActionKey: null,
    inspectedItem: null,
    staleQuery: false,
  }
}

export function getErrorStatus(err: unknown): number | undefined {
  if (err instanceof ApiError) return err.status
  const status = (err as { status?: unknown } | null)?.status
  return typeof status === 'number' ? status : undefined
}

export function mapDiscoveryError(err: unknown): string {
  const status = getErrorStatus(err)
  const code = err instanceof ApiError ? err.code : (err as { code?: unknown } | null)?.code
  if (status === 409) {
    return code === 'idempotency_conflict' ? IDEMPOTENCY_CONFLICT_MESSAGE : STALE_CASE_MESSAGE
  }
  if (status === 404) return 'not available'
  if (status === 503) return 'Discovery service temporarily unavailable — please try again.'
  return err instanceof Error && err.message ? err.message : 'Unable to complete discovery request'
}

export function isAuthError(err: unknown): boolean {
  return getErrorStatus(err) === 401
}

export function isRetryableSearchError(err: unknown): boolean {
  const status = getErrorStatus(err)
  return status === undefined || status >= 500
}

export function inspectDiscoveryItem(
  item: DiscoveryItem,
  sourceBodies?: Record<string, string>,
): InspectedDiscoverySpan {
  if (item.availability === 'metadata_only') {
    return {
      isMetadataOnly: true, statusText: 'metadata only: not read',
      before: '', highlight: '', after: '', excerpt: null, start: null, end: null, contentSha256: item.content_sha256,
    }
  }
  const fullBody = sourceBodies?.[item.source_version_id]
  if (fullBody !== undefined) {
    const before = sliceByCodePoints(fullBody, 0, item.start)
    const highlight = sliceByCodePoints(fullBody, item.start, item.end)
    const after = sliceByCodePoints(fullBody, item.end, Array.from(fullBody).length)
    return {
      isMetadataOnly: false, statusText: 'full text', before, highlight, after,
      excerpt: highlight || item.excerpt, start: item.start, end: item.end, contentSha256: item.content_sha256,
    }
  }
  return {
    isMetadataOnly: false, statusText: 'full text', before: '', highlight: item.excerpt, after: '',
    excerpt: item.excerpt, start: item.start, end: item.end, contentSha256: item.content_sha256,
  }
}

export function formatAttachmentSpan(item: DiscoveryItem): string {
  return item.availability === 'metadata_only' ? 'metadata only: not read' : `${item.source_version_id} [${item.start}..${item.end})`
}
