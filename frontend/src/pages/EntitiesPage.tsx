import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, Navigate, useNavigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { Button, Input } from '@material-tailwind/react'
import { AlertCircle, ArrowUpRight, Inbox, LoaderCircle, Search, UsersRound, Wand } from 'lucide-react'
import { entityTypeIcon, entityTypeLabel } from '../components/entities/entityTypes'
import { JobProgress } from '../components/ui/JobProgress'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { EntityItem } from '../types/dashboard'

const sortOptions = [
  { value: 'emails', label: 'Most emails' },
  { value: 'recent', label: 'Most recent' },
  { value: 'name', label: 'Name A–Z' },
]

function plural(count: number, one: string, many: string) {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`
}

export function EntitiesPage() {
  const { demoMode, dashboard } = useOutletContext<AppOutletContext>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [params] = useSearchParams()
  const [query, setQuery] = useState('')
  const [type, setType] = useState('all')
  const [sort, setSort] = useState('emails')
  const entities = useQuery({ queryKey: ['entities'], queryFn: ({ signal }) => api.entities(signal), enabled: !demoMode })
  const settings = useQuery({ queryKey: ['settings-status'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode })
  const geminiReady = !!settings.data?.gemini_configured && !!settings.data?.gemini_model

  const job = dashboard.data?.latest_job
  const jobRunning = ['queued', 'running'].includes(job?.status ?? '')
  const organizeJob = job?.job_type === 'knowledge_organize_entities' ? job : null
  const organizing = !!organizeJob && ['queued', 'running'].includes(organizeJob.status)
  const organize = useMutation({
    mutationFn: () => api.organizeKnowledge('entities', 'full'),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
  })

  const items = entities.data?.items ?? []
  const typeCounts = useMemo(() => {
    const counts = new Map<string, number>()
    for (const item of items) counts.set(item.entity_type, (counts.get(item.entity_type) ?? 0) + 1)
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [items])
  const visible = useMemo(() => {
    const search = query.trim().toLocaleLowerCase()
    const filtered = items.filter((item: EntityItem) =>
      (type === 'all' || item.entity_type === type)
      && (!search || [item.name, item.description ?? '', ...item.aliases].join(' ').toLocaleLowerCase().includes(search)),
    )
    if (sort === 'name') return [...filtered].sort((a, b) => a.name.localeCompare(b.name))
    if (sort === 'recent') return [...filtered].sort((a, b) => (b.last_email_at ?? '').localeCompare(a.last_email_at ?? ''))
    return filtered
  }, [items, query, sort, type])

  function startOrganize() {
    const confirmed = window.confirm(
      'Organize entities with Gemini? It merges different spellings of the same company, brand, or person (for example Amazon.de and Amazon EU into Amazon) and updates every email. Different entities are never grouped together. Entities you created or edited stay as they are.',
    )
    if (confirmed) organize.mutate()
  }

  // Older links opened an entity with ?open=<id>; it now has its own page.
  const legacyOpen = Number(params.get('open'))
  if (legacyOpen) return <Navigate to={`/entities/${legacyOpen}`} replace />

  return (
    <div className="email-explorer entities-page">
      <div className="email-explorer-heading">
        <div><h1>Entities</h1><p>Companies, brands, people, services, and organizations that send you email or appear in it. Open one to see its senders, emails, documents, and why you hear from it.</p></div>
        {!demoMode && <div className="explorer-heading-actions">
          {entities.data && <div className="email-result-total"><b>{items.length.toLocaleString()}</b><span>{items.length === 1 ? 'entity' : 'entities'}</span></div>}
          <Button className="button button-secondary" onClick={startOrganize} disabled={!geminiReady || jobRunning || organize.isPending || items.length === 0} title={geminiReady ? 'Merge duplicate entities with AI' : 'Set GEMINI_API_KEY and GEMINI_MODEL to use AI'}>
            {organizing || organize.isPending ? <LoaderCircle className="spin" size={14} /> : <Wand size={14} />} {organizing ? 'Organizing…' : 'Organize entities'}
          </Button>
          <Link className="subtle-link explorer-knowledge-link" to="/knowledge?tab=entities">Edit list <ArrowUpRight size={13} /></Link>
        </div>}
      </div>
      {organize.isError && <div className="inline-error" role="alert">{organize.error.message}</div>}
      {(organize.isPending || organizing) && <JobProgress job={organizeJob} startingMessage="Starting to organize entities…" label="Organizing entities" completedLabel="organized" />}
      {!organizing && organizeJob?.status === 'completed' && organizeJob.message && <div className="knowledge-notice" role="status">{organizeJob.message}</div>}

      {!demoMode && items.length > 0 && <div className="entities-toolbar">
        <label className="archive-explorer-search"><Search size={17} /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search entities or other names" aria-label="Search entities" />{query && <Button type="button" onClick={() => setQuery('')}>Clear</Button>}</label>
        <MaterialSelect value={sort} onValueChange={setSort} ariaLabel="Sort entities" className="email-filter-select" options={sortOptions} />
      </div>}
      {!demoMode && typeCounts.length > 1 && <div className="knowledge-section-tabs entity-type-filter" aria-label="Filter by type">
        {[['all', items.length] as const, ...typeCounts].map(([value, count]) => <Button key={value} type="button" size="sm" variant={type === value ? 'solid' : 'outline'} color={type === value ? 'primary' : 'secondary'} aria-pressed={type === value} onClick={() => setType(value)} className="knowledge-section-tab">{value === 'all' ? 'All types' : entityTypeLabel(value)}<span>{count}</span></Button>)}
      </div>}

      {demoMode ? <div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore entities</b><span>Demo preview data stays separate from the real email archive.</span></div>
        : entities.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading entities…</div>
          : entities.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load entities</b><span>{entities.error.message}</span></div>
            : visible.length === 0 ? <div className="email-explorer-empty"><UsersRound size={24} /><b>{items.length ? 'No entities match these filters' : 'No entities yet'}</b><span>{items.length ? 'Try another search or type.' : 'Entities appear after emails are analyzed. New names wait in the Knowledge center until they are organized.'}</span></div>
              : <section className="archive-explorer-grid" aria-label="Entities">
                {visible.map((item) => {
                  const Icon = entityTypeIcon(item.entity_type)
                  return (
                    <Button key={item.id} className="archive-explorer-card entity-card" onClick={() => navigate(`/entities/${item.id}`)}>
                      <span className="archive-explorer-card-icon"><Icon size={18} /></span>
                      <span className="archive-explorer-card-main">
                        <b title={item.name}>{item.name}</b>
                        <small>{entityTypeLabel(item.entity_type)} · {plural(item.email_count, 'email', 'emails')}{item.unread_count ? ` · ${item.unread_count.toLocaleString()} unread` : ''}</small>
                        <small className="entity-card-aliases" title={item.aliases.join(', ')}>{plural(item.sender_count, 'sender', 'senders')}{item.aliases.length > 0 ? ` · also ${item.aliases.join(', ')}` : ''}</small>
                      </span>
                      <ArrowUpRight size={16} className="archive-explorer-card-arrow" />
                    </Button>
                  )
                })}
              </section>}
    </div>
  )
}
