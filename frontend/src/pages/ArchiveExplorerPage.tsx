import { Button, Input } from '@material-tailwind/react'
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import { Activity, AlertCircle, ArrowUpRight, FileStack, FolderKanban, Hash, Inbox, LoaderCircle, RefreshCw, Search, UsersRound } from 'lucide-react'
import { api, type FieldReanalysisScope } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { ExplorerResponse } from '../types/dashboard'

const sections: Record<ExplorerResponse['kind'], { title: string; description: string; singular: string; plural: string; filter: string; Icon: typeof FolderKanban }> = {
  categories: { title: 'Categories & Explorer', description: 'Browse your archive by the categories MailPilot assigned to messages.', singular: 'category', plural: 'categories', filter: 'category', Icon: FolderKanban },
  keywords: { title: 'Keywords', description: 'Find recurring topics and open the messages connected to each keyword.', singular: 'keyword', plural: 'keywords', filter: 'keyword', Icon: Hash },
  senders: { title: 'Companies & Senders', description: 'See who appears in your archive and quickly open their messages.', singular: 'sender', plural: 'senders', filter: 'sender', Icon: UsersRound },
  documents: { title: 'Receipts & Documents', description: 'Browse messages that MailPilot identified as receipts or other documents.', singular: 'document type', plural: 'document types', filter: 'document_type', Icon: FileStack },
}

export function ArchiveExplorerPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const { demoMode, dashboard } = useOutletContext<AppOutletContext>()
  const queryClient = useQueryClient()
  const kind = location.pathname.slice(1) as ExplorerResponse['kind']
  const section = sections[kind] ?? sections.categories
  const { Icon } = section
  const [query, setQuery] = useState('')
  const resyncScope: FieldReanalysisScope | null = kind === 'categories' || kind === 'keywords' || kind === 'documents' ? kind : null
  const resyncLabel = kind === 'documents' ? 'document types' : kind
  const activeJob = dashboard.data?.latest_job
  const totalEmails = dashboard.data?.stats.total_emails ?? 0
  const analyzedEmails = Math.max(0, totalEmails - (dashboard.data?.stats.unclassified_emails ?? 0))
  const jobRunning = ['queued', 'running'].includes(dashboard.data?.latest_job?.status ?? '')
  const scopeJob = activeJob?.job_type === `ai_resync_${resyncScope}` ? activeJob : null
  const resyncRunning = !!scopeJob && ['queued', 'running'].includes(scopeJob.status)
  const resyncProcessed = (scopeJob?.completed_items ?? 0) + (scopeJob?.failed_items ?? 0)
  const resyncPercent = scopeJob?.total_items ? Math.min(100, Math.round((resyncProcessed / scopeJob.total_items) * 100)) : 0
  const resyncMutation = useMutation({
    mutationFn: (scope: FieldReanalysisScope) => api.resyncField(scope),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
    },
  })
  const result = useQuery({
    queryKey: ['explorer', kind],
    queryFn: ({ signal }) => api.explorer(kind, signal),
    enabled: !demoMode && kind in sections,
    refetchInterval: () => jobRunning ? 2000 : false,
  })
  const items = useMemo(() => result.data?.items.filter((item) =>
    `${item.name} ${item.key}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()),
  ) ?? [], [query, result.data])

  function startResync() {
    if (!resyncScope) return
    const confirmed = window.confirm(
      `Re-run AI ${resyncLabel} for all analyzed emails (${analyzedEmails.toLocaleString()})? Only ${resyncLabel} will be changed. Each email saves as it finishes.`,
    )
    if (confirmed) resyncMutation.mutate(resyncScope)
  }

  return (
    <div className="email-explorer archive-explorer">
      <div className="email-explorer-heading">
        <div><span className="eyebrow"><span className="eyebrow-mark" /> LOCAL ARCHIVE EXPLORER</span><h1>{section.title}</h1><p>{section.description}</p></div>
        <div className="explorer-heading-actions">
          {!demoMode && result.data && <div className="email-result-total"><b>{result.data.items.length.toLocaleString()}</b><span>{result.data.items.length === 1 ? section.singular : section.plural}</span></div>}
          {!demoMode && resyncScope && <Button className="button button-secondary explorer-resync-button" onClick={startResync} disabled={jobRunning || resyncMutation.isPending || analyzedEmails === 0}>
            <RefreshCw className={resyncRunning ? 'spin' : ''} size={14} />
            {resyncRunning ? 'Resyncing…' : resyncMutation.isPending ? 'Starting…' : `Resync ${resyncLabel}`}
          </Button>}
        </div>
      </div>
      {!demoMode && <label className="archive-explorer-search"><Search size={17} /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`Search ${section.plural}`} aria-label={`Search ${section.plural}`} />{query && <Button type="button" onClick={() => setQuery('')}>Clear</Button>}</label>}
      {resyncMutation.isError && <div className="inline-error" role="alert">{resyncMutation.error.message}</div>}
      {!demoMode && resyncScope && (resyncMutation.isPending || resyncRunning) && <div className="analysis-progress" role="status" aria-live="polite">
        <div className="analysis-progress-heading"><div><Activity size={14} /><span>{scopeJob?.message ?? `Starting ${resyncLabel} resync…`}</span></div><b>{resyncPercent}%</b></div>
        <div className="analysis-progress-track" role="progressbar" aria-label={`${resyncLabel} resync progress`} aria-valuemin={0} aria-valuemax={Math.max(scopeJob?.total_items ?? 0, 1)} aria-valuenow={Math.min(resyncProcessed, scopeJob?.total_items ?? 0)}><span style={{ width: `${resyncPercent}%` }} /></div>
        <div className="analysis-progress-counts"><span>{resyncProcessed.toLocaleString()} of {(scopeJob?.total_items ?? 0).toLocaleString()} processed</span><span>{(scopeJob?.completed_items ?? 0).toLocaleString()} saved · {(scopeJob?.failed_items ?? 0).toLocaleString()} need retry</span></div>
      </div>}
      {!resyncMutation.isPending && scopeJob?.status === 'completed' && scopeJob.failed_items > 0 && <div className="inline-error" role="alert">{scopeJob.message}</div>}
      {demoMode ? <div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore {section.plural}</b><span>Demo preview data stays separate from the real email archive.</span></div>
        : result.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading archive summaries...</div>
          : result.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load archive summaries</b><span>{result.error.message}</span></div>
            : items.length === 0 ? <div className="email-explorer-empty"><Inbox size={24} /><b>{query ? `No ${section.plural} match your search` : `No ${section.plural} found yet`}</b><span>{query ? 'Try a shorter search.' : 'Sync Gmail and classify messages to build this explorer.'}</span></div>
              : <section className="archive-explorer-grid" aria-label={section.title}>
                {items.map((item) => <Button className="archive-explorer-card" key={item.key} onClick={() => navigate(`/emails?${section.filter}=${encodeURIComponent(item.key)}`)}>
                  <span className="archive-explorer-card-icon"><Icon size={18} /></span>
                  <span className="archive-explorer-card-main"><b title={item.name}>{item.name}</b><small>{item.total_emails.toLocaleString()} {item.total_emails === 1 ? 'message' : 'messages'}{item.unread_emails ? ` · ${item.unread_emails.toLocaleString()} unread` : ''}</small></span>
                  <ArrowUpRight size={16} className="archive-explorer-card-arrow" />
                </Button>)}
              </section>}
    </div>
  )
}
