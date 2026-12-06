import type { AccountSummary, CleanupAction, CleanupActionResult, CleanupBatch, CleanupDismissed, CleanupEmailSample, CleanupProposal, CleanupRule, DashboardResponse, EmailDetail, EmailSearchResponse, EntityDetail, EntityItem, EntityRecap, ExplorerResponse, GmailStatusResponse, JobStartResponse, JobSummary, KnowledgeCandidate, KnowledgeConcept, KnowledgeSection, KnowledgeSectionId, KnowledgeSummary } from '../types/dashboard'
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
  cleanupEmails: (proposalId: number, signal?: AbortSignal) => request<CleanupEmailSample[]>(`/cleanup/proposals/${proposalId}/emails`, { signal }),
  scanCleanup: () => request<{ created: number; updated: number; message: string }>('/cleanup/scan', { method: 'POST' }),
  applyCleanup: (proposalId: number, action: CleanupAction, emailIds?: number[]) => request<CleanupActionResult>(`/cleanup/proposals/${proposalId}/apply`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, email_ids: emailIds ?? null }) }),
  unsubscribe: (proposalId: number) => request<{ method: 'one_click' | 'link' | 'mailto'; url: string; message: string }>(`/cleanup/proposals/${proposalId}/unsubscribe`, { method: 'POST' }),
  snoozeCleanup: (proposalId: number) => request<{ status: string; message: string }>(`/cleanup/proposals/${proposalId}/snooze`, { method: 'POST' }),
  neverCleanup: (proposalId: number) => request<{ status: string; message: string }>(`/cleanup/proposals/${proposalId}/never`, { method: 'POST' }),
  cleanupDismissed: (signal?: AbortSignal) => request<{ items: CleanupDismissed[] }>('/cleanup/dismissed', { signal }),
  restoreCleanup: (kind: CleanupDismissed['kind'], id: number) => request<{ status: string; message: string }>(`/cleanup/dismissed/${kind}/${id}/restore`, { method: 'POST' }),
  createCleanupRule: (proposalId: number, action: CleanupAction, minAgeDays = 30) => request<CleanupRule>(`/cleanup/proposals/${proposalId}/rule`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action, min_age_days: minAgeDays }) }),
  cleanupRules: (signal?: AbortSignal) => request<CleanupRule[]>('/cleanup/rules', { signal }),
  updateCleanupRule: (ruleId: number, changes: Partial<Pick<CleanupRule, 'enabled' | 'action' | 'min_age_days'>>) => request<CleanupRule>(`/cleanup/rules/${ruleId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(changes) }),
  deleteCleanupRule: (ruleId: number) => request<{ status: string }>(`/cleanup/rules/${ruleId}`, { method: 'DELETE' }),
  cleanupHistory: (signal?: AbortSignal) => request<{ items: CleanupBatch[] }>('/cleanup/history', { signal }),
  undoCleanup: (batchId: string) => request<{ status: string; restored: number }>(`/cleanup/history/${batchId}/undo`, { method: 'POST' }),
  setCleanupAccess: (accountId: number, allow: boolean) => request<{ job_id?: number; status?: string }>(`/accounts/${accountId}/cleanup-access`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ allow }) }),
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
  updateKnowledgeConcept: (section: KnowledgeConceptSection, id: number, concept: { name?: string; description?: string | null; entity_type?: string | null; protected?: boolean }) => request<KnowledgeConcept>(`/knowledge/concepts/${section}/${id}`, {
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
