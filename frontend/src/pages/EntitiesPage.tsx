import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useNavigate, useOutletContext, useSearchParams } from 'react-router-dom'
import { Button, Input } from '@material-tailwind/react'
import { AlertCircle, ArrowUpRight, Check, ChevronDown, Inbox, LoaderCircle, Merge, Search, UsersRound, X } from 'lucide-react'
import { entityTypeIcon, entityTypeLabel } from '../components/entities/entityTypes'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { EntityItem, KnowledgeCandidate } from '../types/dashboard'

const sortOptions = [
  { value: 'emails', label: 'Most emails' },
  { value: 'recent', label: 'Most recent' },
  { value: 'name', label: 'Name A–Z' },
]

function plural(count: number, one: string, many: string) {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`
}

function ReviewQueue({ candidates }: { candidates: KnowledgeCandidate[] }) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(true)
  const review = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: 'create' | 'merge' | 'reject' }) => api.reviewCandidate(id, decision),
    onSuccess: () => {
      for (const key of ['entity-candidates', 'entities', 'entity', 'knowledge-summary', 'email']) void queryClient.invalidateQueries({ queryKey: [key] })
    },
  })
  return (
    <section className="knowledge-panel knowledge-collapsible entity-review">
      <div className="knowledge-panel-heading">
        <button type="button" className="knowledge-collapse-toggle" aria-expanded={open} aria-controls="entity-review-list" onClick={() => setOpen((value) => !value)}>
          <ChevronDown size={16} className={`knowledge-chevron ${open ? 'knowledge-chevron-open' : ''}`} />
          <span className="knowledge-panel-icon"><UsersRound size={16} /></span>
          <span className="knowledge-collapse-copy"><b>Awaiting review</b><small>The AI was not sure whether these are new or match an entity you already have.</small></span>
          <span className="knowledge-collapse-count">{candidates.length.toLocaleString()}</span>
        </button>
      </div>
      {open && <div id="entity-review-list">
        {review.isError && <div className="inline-error" role="alert">{review.error.message}</div>}
        <ul className="discovery-list">
          {candidates.map((candidate) => (
            <li key={candidate.id} className="discovery-row">
              <div className="discovery-copy"><b>{candidate.candidate_name}</b><small>{candidate.description || candidate.evidence || 'No description'}</small></div>
              <div className="discovery-actions">
                <Button size="sm" color="primary" onClick={() => review.mutate({ id: candidate.id, decision: 'create' })} disabled={review.isPending}><Check size={13} /> Add</Button>
                {candidate.proposed_match_id && <Button size="sm" variant="outline" color="secondary" onClick={() => review.mutate({ id: candidate.id, decision: 'merge' })} disabled={review.isPending}><Merge size={13} /> Same as suggestion</Button>}
                <Button size="sm" variant="ghost" color="error" onClick={() => review.mutate({ id: candidate.id, decision: 'reject' })} disabled={review.isPending}><X size={13} /> Reject</Button>
              </div>
            </li>
          ))}
        </ul>
      </div>}
    </section>
  )
}

export function EntitiesPage() {
  const { demoMode } = useOutletContext<AppOutletContext>()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [query, setQuery] = useState('')
  const [type, setType] = useState('all')
  const [sort, setSort] = useState('emails')
  const entities = useQuery({ queryKey: ['entities'], queryFn: ({ signal }) => api.entities(signal), enabled: !demoMode })
  const candidates = useQuery({ queryKey: ['entity-candidates'], queryFn: ({ signal }) => api.knowledgeCandidates('entity', signal), enabled: !demoMode })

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

  // Older links opened an entity with ?open=<id>; it now has its own page.
  const legacyOpen = Number(params.get('open'))
  if (legacyOpen) return <Navigate to={`/entities/${legacyOpen}`} replace />

  return (
    <div className="email-explorer entities-page">
      <div className="email-explorer-heading">
        <div><h1>Entities</h1><p>Companies, brands, people, services, and organizations that send you email or appear in it. Open one to see its senders, emails, documents, and why you hear from it.</p></div>
        {!demoMode && entities.data && <div className="email-result-total"><b>{items.length.toLocaleString()}</b><span>{items.length === 1 ? 'entity' : 'entities'}</span></div>}
      </div>

      {!demoMode && (candidates.data?.length ?? 0) > 0 && <ReviewQueue candidates={candidates.data!} />}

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
            : visible.length === 0 ? <div className="email-explorer-empty"><UsersRound size={24} /><b>{items.length ? 'No entities match these filters' : 'No entities found yet'}</b><span>{items.length ? 'Try another search or type.' : 'Entities appear after emails are analyzed. Start analysis in Settings.'}</span></div>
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
