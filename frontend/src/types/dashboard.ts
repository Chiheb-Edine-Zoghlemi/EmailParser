export interface DashboardStats {
  total_emails: number
  inbox_emails: number
  unread_emails: number
  important_emails: number
  document_emails: number
  emails_requiring_action: number
  cleanup_proposals: number
  unclassified_emails: number
  pending_knowledge_reviews: number
  classification_coverage: number
}

export interface CategorySummary {
  id: number
  name: string
  total_emails: number
  unread_emails: number
}

export interface ExplorerItem {
  key: string
  name: string
  total_emails: number
  unread_emails: number
}

export interface ExplorerResponse {
  kind: 'categories' | 'keywords' | 'documents'
  items: ExplorerItem[]
}

export interface CleanupEmailSample {
  id: number
  subject: string
  sender_name: string | null
  sender_email: string
  received_at: string | null
  importance_score: number
}

export interface CleanupProposal {
  id: number
  group_name: string
  reason: string
  recommended_action: string
  confidence: number | null
  status: string
  email_count: number
  samples: CleanupEmailSample[]
  sender_email: string | null
}

export interface CleanupHistoryItem {
  id: number
  proposal_id: number | null
  email_id: number | null
  action: string
  result: string
  approved_by_user: boolean
  created_at: string
  details: Record<string, unknown>
}

export interface JobSummary {
  id: number
  job_type: string
  status: string
  total_items: number
  completed_items: number
  failed_items: number
  message: string | null
  created_at: string
}

export interface DashboardResponse {
  stats: DashboardStats
  categories: CategorySummary[]
  latest_job: JobSummary | null
  last_successful_sync_at: string | null
  generated_at: string
}

export interface GmailStatusResponse {
  connected: boolean
  credentials_configured: boolean
  account_email: string | null
  status: string
  last_successful_sync_at: string | null
}

export interface AccountSummary {
  id: number
  email: string
  /** A sign-in token exists for this account. */
  signed_in: boolean
  status: string
  last_successful_sync_at: string | null
  resume_available: boolean
  email_count: number
  unread_count: number
  created_at: string | null
}

export interface JobStartResponse {
  job_id: number
}

export interface KnowledgeCandidate {
  id: number
  candidate_name: string
  concept_type: string
  description: string | null
  source_email_id: number | null
  proposed_match_id: number | null
  confidence: number | null
  evidence: string | null
  status: string
  created_at: string
}

export interface KnowledgeSummary {
  category_count: number
  entity_count: number
  keyword_count: number
  document_type_count: number
  unassigned_label_count: number
  pending_entity_review_count: number
}

export type KnowledgeSectionId = 'categories' | 'keywords' | 'documents' | 'entities'

export interface KnowledgeConcept {
  id: number
  name: string
  description: string | null
  email_count: number
  user_defined: boolean
  /** Entities only: company, person, ... */
  entity_type?: string | null
}

export interface KnowledgeLabel {
  name: string
  email_count: number
  /** How the raw label is matched: assigned by the user, same name as the concept, or placed by AI. */
  assigned_by: 'user' | 'name' | 'ai' | null
}

export interface KnowledgeConceptDetail extends KnowledgeConcept {
  labels: KnowledgeLabel[]
}

export interface KnowledgeSection {
  section: KnowledgeSectionId
  concepts: KnowledgeConceptDetail[]
  discoveries: KnowledgeLabel[]
  label_count: number
  assigned_label_count: number
}

export interface EntityItem {
  id: number
  name: string
  entity_type: string
  description: string | null
  email_count: number
  unread_count: number
  last_email_at: string | null
  aliases: string[]
  sender_count: number
}

export interface NamedCount {
  name: string
  email_count: number
}

export type RelationshipKind =
  | 'purchase' | 'subscription' | 'account' | 'billing' | 'delivery' | 'travel' | 'newsletter'
  | 'marketing' | 'support' | 'security' | 'work' | 'personal' | 'other'

export interface EntityRecap {
  summary: string
  reasons: { kind: RelationshipKind; detail: string }[]
  generated_at: string | null
  email_count: number
  /** New emails arrived since the recap was written. */
  stale: boolean
}

export interface EntityDetail extends EntityItem {
  first_email_at: string | null
  senders: { email: string; name: string | null; email_count: number; last_email_at: string | null; sends_as_entity: boolean }[]
  categories: NamedCount[]
  document_types: NamedCount[]
  documents: { email_id: number; subject: string; document_type: string; received_at: string | null; attachments: string[] }[]
  keywords: NamedCount[]
  recap: EntityRecap | null
}

export interface EmailListItem {
  id: number
  gmail_id: string
  sender_name: string | null
  sender_email: string
  subject: string
  preview: string
  received_at: string | null
  is_read: boolean
  has_attachments: boolean
  main_category: string | null
  document_type: string | null
  keywords: string[]
  importance_score: number
  urgency_score: number
  requires_action: boolean
  requires_reply: boolean
}

export interface EmailDetail extends EmailListItem {
  thread_id: string | null
  recipient: string | null
  body_text: string
  body_html: string
  gmail_labels: string[]
  attachments: { id: number; filename: string; mime_type: string | null; size_bytes: number | null; is_inline: boolean }[]
  entities: { id: number; name: string; entity_type: string }[]
  summary: string | null
  reasoning: string | null
  recommendation: string | null
  confidence: number | null
  deadline: string | null
  extracted_data: Record<string, unknown>
  classification_history: {
    id: number
    main_category: string | null
    document_type: string | null
    importance_score: number
    urgency_score: number
    requires_action: boolean
    requires_reply: boolean
    created_at: string
    ai_model: string | null
  }[]
}

export interface EmailSearchResponse {
  items: EmailListItem[]
  total: number
  page: number
  page_size: number
}
