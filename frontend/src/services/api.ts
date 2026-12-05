import type { AccountSummary, CleanupHistoryItem, CleanupProposal, DashboardResponse, EmailDetail, EmailSearchResponse, EntityDetail, EntityItem, EntityRecap, ExplorerResponse, GmailStatusResponse, JobStartResponse, JobSummary, KnowledgeCandidate, KnowledgeConcept, KnowledgeSection, KnowledgeSectionId, KnowledgeSummary } from '../types/dashboard'
import type { SettingsStatusResponse } from '../types/settings'

const API_BASE = '/api/v1'

export type SyncRequestOptions = boolean | { fullResync?: boolean; continueSync?: boolean; accountId?: number | null }
export type KnowledgeConceptSection = KnowledgeSectionId
export type OrganizeMode = 'full' | 'new'

/** The backend refuses state-changing calls without this header (blocks cross-site requests). */
const CLIENT_HEADER = { 'X-MailPilot-Client': '1' }

/**
 * The account chosen in the top bar. Every GET request is limited to it, so
 * pages do not pass it around; endpoints that are not per account ignore it.
 */
let accountScope: number | null = null

export function setAccountScope(accountId: number | null) {
  accountScope = accountId
}

function scoped(path: string, method: string | undefined) {
  if (accountScope === null || (method && method !== 'GET')) return path
  return `${path}${path.includes('?') ? '&' : '?'}account_id=${accountScope}`
}

/** Link to open (or download) an attachment; the browser fetches it directly. */
export function attachmentUrl(emailId: number, attachmentId: number, download = false) {
  return `${API_BASE}/emails/${emailId}/attachments/${attachmentId}${download ? '?download=true' : ''}`
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${scoped(path, options.method)}`, {
    ...options,
    headers: { Accept: 'application/json', ...CLIENT_HEADER, ...options.headers },
  })

  if (!response.ok) {
    const responseText = await response.text().catch(() => '')
    let detail = responseText
    try {
      detail = JSON.parse(responseText).detail ?? responseText
    } catch {
      // Keep a plain text error response readable.
    }
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return (await response.json()) as T
}

export const api = {
  dashboard: (signal?: AbortSignal) => request<DashboardResponse>('/dashboard', { signal }),
  gmailStatus: (signal?: AbortSignal) => request<GmailStatusResponse>('/gmail/status', { signal }),
  connectGmail: () => request<JobStartResponse>('/gmail/connect', { method: 'POST' }),
  syncGmail: (options: SyncRequestOptions = false) => {
    const fullResync = typeof options === 'boolean' ? options : options.fullResync ?? false
    const continueSync = typeof options === 'boolean' ? false : options.continueSync ?? false
    const accountId = typeof options === 'boolean' ? null : options.accountId ?? null
    return request<JobStartResponse>('/gmail/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ full_resync: fullResync, continue_sync: continueSync, account_id: accountId }),
    })
  },
  job: (jobId: number, signal?: AbortSignal) => request<JobSummary>(`/jobs/${jobId}`, { signal }),
  accounts: (signal?: AbortSignal) => request<AccountSummary[]>('/accounts', { signal }),
  removeAccount: (accountId: number) => request<{ status: string; removed_emails: number }>(`/accounts/${accountId}`, { method: 'DELETE' }),
  settingsStatus: (signal?: AbortSignal) => request<SettingsStatusResponse>('/settings/status', { signal }),
  updateAiBatchSize: (aiBatchSize: number) => request<SettingsStatusResponse>('/settings/ai', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ai_batch_size: aiBatchSize }),
  }),
  startClassification: (fullReprocess = false) => request<JobStartResponse>('/ai/classify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_reprocess: fullReprocess }),
  }),
  searchEmails: (filters: Record<string, string | number | boolean | undefined>, signal?: AbortSignal) => {
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => {
      if (value !== undefined && value !== '') params.set(key, String(value))
    })
    return request<EmailSearchResponse>(`/emails?${params.toString()}`, { signal })
  },
  emailDetail: (emailId: number, signal?: AbortSignal) => request<EmailDetail>(`/emails/${emailId}`, { signal }),
  explorer: (kind: ExplorerResponse['kind'], signal?: AbortSignal) => request<ExplorerResponse>(`/explorers/${kind}`, { signal }),
  cleanupProposals: (signal?: AbortSignal) => request<{ items: CleanupProposal[] }>('/cleanup/proposals', { signal }),
  scanCleanup: () => request<{ created: number; message: string }>('/cleanup/scan', { method: 'POST' }),
  dismissCleanup: (proposalId: number) => request<{ proposal_id: number; status: string; message: string }>(`/cleanup/proposals/${proposalId}/dismiss`, { method: 'POST' }),
  archiveCleanup: (proposalId: number) => request<{ proposal_id: number; status: string; succeeded: number; failed: number; message: string }>(`/cleanup/proposals/${proposalId}/archive`, { method: 'POST' }),
  cleanupHistory: (signal?: AbortSignal) => request<{ items: CleanupHistoryItem[] }>('/cleanup/history', { signal }),
  knowledgeSummary: (signal?: AbortSignal) => request<KnowledgeSummary>('/knowledge/summary', { signal }),
  knowledgeSection: (section: KnowledgeSectionId, signal?: AbortSignal) => request<KnowledgeSection>(`/knowledge/sections/${section}`, { signal }),
  organizeKnowledge: (section: KnowledgeSectionId, mode: OrganizeMode) => request<JobStartResponse>(`/knowledge/sections/${section}/organize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  }),
  assignLabel: (section: KnowledgeSectionId, assignment: { label: string; concept_id?: number | null; new_concept_name?: string | null }) => request<{ status: string; concept_id: number | null; affected_emails: number }>(`/knowledge/sections/${section}/labels`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(assignment),
  }),
  createKnowledgeConcept: (section: KnowledgeConceptSection, concept: { name: string; description?: string | null; entity_type?: string | null }) => request<KnowledgeConcept>(`/knowledge/concepts/${section}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(concept),
  }),
  updateKnowledgeConcept: (section: KnowledgeConceptSection, id: number, concept: { name: string; description?: string | null; entity_type?: string | null }) => request<KnowledgeConcept>(`/knowledge/concepts/${section}/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(concept),
  }),
  deleteKnowledgeConcept: (section: KnowledgeConceptSection, id: number) => request<{ status: string; concept_id: number; affected_emails: number }>(`/knowledge/concepts/${section}/${id}`, { method: 'DELETE' }),
  knowledgeCandidates: (conceptType?: string, signal?: AbortSignal) => request<KnowledgeCandidate[]>(`/knowledge/candidates${conceptType ? `?concept_type=${encodeURIComponent(conceptType)}` : ''}`, { signal }),
  entities: (signal?: AbortSignal) => request<{ items: EntityItem[] }>('/entities', { signal }),
  entity: (entityId: number, signal?: AbortSignal) => request<EntityDetail>(`/entities/${entityId}`, { signal }),
  refreshEntityRecap: (entityId: number) => request<EntityRecap>(`/entities/${entityId}/recap`, { method: 'POST' }),
  pauseJob: (jobId: number) => request<JobSummary>(`/jobs/${jobId}/pause`, { method: 'POST' }),
  reviewCandidate: (candidateId: number, decision: 'create' | 'merge' | 'reject') => request<{ status: string; decision: string; concept_id: number | null }>(`/knowledge/candidates/${candidateId}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ decision }),
  }),
}
