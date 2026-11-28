import type { DashboardResponse } from '../types/dashboard'

// This fixture is shown only when VITE_DEMO_MODE=true and is always labeled in the UI.
export const demoDashboard: DashboardResponse = {
  stats: {
    total_emails: 1248,
    inbox_emails: 83,
    unread_emails: 14,
    important_emails: 32,
    document_emails: 96,
    emails_requiring_action: 7,
    cleanup_proposals: 3,
    unclassified_emails: 214,
    pending_knowledge_reviews: 9,
    classification_coverage: 82.9,
  },
  categories: [
    { id: 1, name: 'Finance', total_emails: 204, unread_emails: 2 },
    { id: 2, name: 'Travel', total_emails: 76, unread_emails: 1 },
    { id: 3, name: 'Work', total_emails: 318, unread_emails: 5 },
    { id: 4, name: 'Shopping', total_emails: 192, unread_emails: 2 },
    { id: 5, name: 'Marketing', total_emails: 241, unread_emails: 1 },
  ],
  latest_job: {
    id: 1,
    job_type: 'Initial sync',
    status: 'completed',
    total_items: 1248,
    completed_items: 1248,
    failed_items: 0,
    message: 'Demo snapshot only',
    created_at: '2026-11-28T09:30:00Z',
  },
  last_successful_sync_at: '2026-11-28T09:30:00Z',
  generated_at: '2026-11-28T10:00:00Z',
}
