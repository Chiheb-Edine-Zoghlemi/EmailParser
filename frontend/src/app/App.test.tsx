import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter } from 'react-router-dom'
import { App } from './App'
import { ThemeProvider } from '../context/ThemeProvider'

describe('application shell', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        stats: { total_emails: 0, inbox_emails: 0, unread_emails: 0, important_emails: 0, document_emails: 0, emails_requiring_action: 0, cleanup_proposals: 0, unclassified_emails: 0, pending_knowledge_reviews: 0, classification_coverage: 0 },
        categories: [], latest_job: null, last_successful_sync_at: null, generated_at: new Date().toISOString(),
      }),
    }))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows the overview navigation and theme control', () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={queryClient}>
        <ThemeProvider>
          <BrowserRouter><App /></BrowserRouter>
        </ThemeProvider>
      </QueryClientProvider>,
    )
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument()
    expect(screen.getByRole('radiogroup', { name: 'Color theme' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Overview/ })).toBeInTheDocument()
  })
})
