import { Button, Input } from '@material-tailwind/react'
import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useNavigate, useOutletContext } from 'react-router-dom'
import { AlertCircle, ArrowUpRight, FileStack, FolderKanban, Hash, Inbox, LoaderCircle, Search, UsersRound, Wand } from 'lucide-react'
import { JobProgress } from '../components/ui/JobProgress'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { ExplorerResponse } from '../types/dashboard'

const sections: Record<ExplorerResponse['kind'], { title: string; description: string; singular: string; plural: string; filter: string; extraFilter?: string; Icon: typeof FolderKanban }> = {
  categories: { title: 'Categories & Explorer', description: 'Browse your archive by the categories MailPilot assigned to messages.', singular: 'category', plural: 'categories', filter: 'category', Icon: FolderKanban },
  keywords: { title: 'Keywords', description: 'Find recurring topics and open the messages connected to each keyword.', singular: 'keyword', plural: 'keywords', filter: 'keyword', Icon: Hash },
  senders: { title: 'Companies & Senders', description: 'See who appears in your archive and quickly open their messages.', singular: 'sender', plural: 'senders', filter: 'sender', Icon: UsersRound },
  documents: { title: 'Documents', description: 'Emails with attachments, grouped by what they are: receipts, invoices, flight tickets, bank statements, contracts, and more.', singular: 'document type', plural: 'document types', filter: 'document_type', extraFilter: '&has_attachments=true', Icon: FileStack },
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
  const organizeScope = kind === 'categories' || kind === 'keywords' || kind === 'documents' ? kind : null
  const activeJob = dashboard.data?.latest_job
  const jobRunning = ['queued', 'running'].includes(activeJob?.status ?? '')
  const scopeJob = organizeScope && activeJob?.job_type === `knowledge_organize_${organizeScope}` ? activeJob : null
  const organizing = !!scopeJob && ['queued', 'running'].includes(scopeJob.status)
  const organizeMutation = useMutation({
    mutationFn: () => api.organizeKnowledge(organizeScope!, 'full'),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: ['dashboard'] }) },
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

  function startOrganize() {
    if (!organizeScope) return
    const confirmed = window.confirm(
      `Organize ${section.plural} with Gemini? It groups every extracted label into a short list of ${section.plural}, merges duplicates, and updates all emails. ${section.plural.charAt(0).toUpperCase()}${section.plural.slice(1)} you created or edited in the Knowledge center stay as they are.`,
    )
    if (confirmed) organizeMutation.mutate()
  }

  return (
    <div className="email-explorer archive-explorer">
      <div className="email-explorer-heading">
        <div><span className="eyebrow"><span className="eyebrow-mark" /> LOCAL ARCHIVE EXPLORER</span><h1>{section.title}</h1><p>{section.description}</p></div>
        <div className="explorer-heading-actions">
          {!demoMode && result.data && <div className="email-result-total"><b>{result.data.items.length.toLocaleString()}</b><span>{result.data.items.length === 1 ? section.singular : section.plural}</span></div>}
          {!demoMode && organizeScope && <Button className="button button-secondary explorer-resync-button" onClick={startOrganize} disabled={jobRunning || organizeMutation.isPending || !result.data?.items.length} title={`Group ${section.plural} into a short list with AI`}>
            {organizing || organizeMutation.isPending ? <LoaderCircle className="spin" size={14} /> : <Wand size={14} />}
            {organizing ? 'Organizing…' : organizeMutation.isPending ? 'Starting…' : `Organize ${section.plural}`}
          </Button>}
          {!demoMode && organizeScope && <Link className="subtle-link explorer-knowledge-link" to={`/knowledge?tab=${organizeScope}`}>Edit in Knowledge center <ArrowUpRight size={13} /></Link>}
        </div>
      </div>
      {!demoMode && <label className="archive-explorer-search"><Search size={17} /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`Search ${section.plural}`} aria-label={`Search ${section.plural}`} />{query && <Button type="button" onClick={() => setQuery('')}>Clear</Button>}</label>}
      {organizeMutation.isError && <div className="inline-error" role="alert">{organizeMutation.error.message}</div>}
      {!demoMode && organizeScope && (organizeMutation.isPending || organizing) && <JobProgress job={scopeJob} startingMessage={`Starting to organize ${section.plural}…`} label={`Organizing ${section.plural}`} completedLabel="grouped" />}
      {!organizing && scopeJob?.status === 'failed' && <div className="inline-error" role="alert">{scopeJob.message}</div>}
      {demoMode ? <div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore {section.plural}</b><span>Demo preview data stays separate from the real email archive.</span></div>
        : result.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading archive summaries...</div>
          : result.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load archive summaries</b><span>{result.error.message}</span></div>
            : items.length === 0 ? <div className="email-explorer-empty"><Inbox size={24} /><b>{query ? `No ${section.plural} match your search` : `No ${section.plural} found yet`}</b><span>{query ? 'Try a shorter search.' : 'Sync Gmail and classify messages to build this explorer.'}</span></div>
              : <section className="archive-explorer-grid" aria-label={section.title}>
                {items.map((item) => <Button className="archive-explorer-card" key={item.key} onClick={() => navigate(`/emails?${section.filter}=${encodeURIComponent(item.key)}${section.extraFilter ?? ''}`)}>
                  <span className="archive-explorer-card-icon"><Icon size={18} /></span>
                  <span className="archive-explorer-card-main"><b title={item.name}>{item.name}</b><small>{item.total_emails.toLocaleString()} {item.total_emails === 1 ? 'message' : 'messages'}{item.unread_emails ? ` · ${item.unread_emails.toLocaleString()} unread` : ''}</small></span>
                  <ArrowUpRight size={16} className="archive-explorer-card-arrow" />
                </Button>)}
              </section>}
    </div>
  )
}
