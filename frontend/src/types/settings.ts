export interface SettingsStatusResponse {
  gemini_configured: boolean
  gemini_model: string | null
  gmail_modifications_enabled: boolean
  email_batch_size: number
  ai_batch_size: number
  auto_create_entities: boolean
  auto_create_keywords: boolean
  auto_create_document_types: boolean
  auto_create_confidence: number
  review_confidence: number
  pending_analysis_emails: number
  sync_resume_available: boolean
}
