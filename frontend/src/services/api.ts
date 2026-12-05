import type { CleanupHistoryItem, CleanupProposal, DashboardResponse, EmailDetail, EmailSearchResponse, EntityDetail, EntityItem, EntityRecap, ExplorerResponse, GmailStatusResponse, JobStartResponse, JobSummary, KnowledgeCandidate, KnowledgeConcept, KnowledgeSection, KnowledgeSectionId, KnowledgeSummary } from '../types/dashboard'
import type { SettingsStatusResponse } from '../types/settings'

const API_BASE = '/api/v1'

export type SyncRequestOptions = boolean | { fullResync?: boolean; continueSync?: boolean }
export type KnowledgeConceptSection = KnowledgeSectionId
export type OrganizeMode = 'full' | 'new'

/** The backend refuses state-changing calls without this header (blocks cross-site requests). */
const CLIENT_HEADER = { 'X-MailPilot-Client': '1' }

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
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
    return request<JobStartResponse>('/gmail/sync', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ full_resync: fullResync, continue_sync: continueSync }),
    })
  },
  job: (jobId: number, signal?: AbortSignal) => request<JobSummary>(`/jobs/${jobId}`, { signal }),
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
  createKnowledgeConcept: (section: KnowledgeConceptSection, concept: { name: string; description?: string | null }) => request<KnowledgeConcept>(`/knowledge/concepts/${section}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(concept),
  }),
  updateKnowledgeConcept: (section: KnowledgeConceptSection, id: number, concept: { name: string; description?: string | null }) => request<KnowledgeConcept>(`/knowledge/concepts/${section}/${id}`, {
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
