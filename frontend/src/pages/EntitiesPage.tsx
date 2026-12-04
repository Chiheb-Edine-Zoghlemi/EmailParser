import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { Button, Input } from '@material-tailwind/react'
import { AlertCircle, ArrowUpRight, Building2, Check, ChevronDown, Globe, Inbox, Landmark, LoaderCircle, Mail, Merge, Search, ShoppingBag, Tag, UserRound, UsersRound, Wrench, X } from 'lucide-react'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { EntityItem, KnowledgeCandidate } from '../types/dashboard'

const typeIcons: Record<string, typeof Building2> = {
  company: Building2,
  brand: ShoppingBag,
  government: Landmark,
  person: UserRound,
  organization: UsersRound,
  service: Wrench,
  other: Globe,
}

const sortOptions = [
  { value: 'emails', label: 'Most emails' },
  { value: 'recent', label: 'Most recent' },
  { value: 'name', label: 'Name A–Z' },
]

function typeLabel(value: string) {
  return value.charAt(0).toUpperCase() + value.slice(1)
}

function dateLabel(value: string | null) {
  if (!value) return 'No date'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'No date' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function EntityDetailPanel({ entityId, onClose }: { entityId: number; onClose: () => void }) {
  const detail = useQuery({ queryKey: ['entity', entityId], queryFn: ({ signal }) => api.entity(entityId, signal) })
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])
  const Icon = typeIcons[detail.data?.entity_type ?? 'other'] ?? Globe

  return (
    <div className="email-detail-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="entity-detail-panel" role="dialog" aria-modal="true" aria-label="Entity details">
        <div className="email-detail-heading">
          <div className="entity-detail-title"><span className="entity-icon entity-icon-large"><Icon size={20} /></span><div><span className="eyebrow"><span className="eyebrow-mark" /> {detail.data ? typeLabel(detail.data.entity_type).toUpperCase() : 'ENTITY'}</span><h2>{detail.data?.name ?? (detail.isError ? 'Entity unavailable' : 'Loading…')}</h2></div></div>
          <Button className="icon-button" onClick={onClose} aria-label="Close entity details"><X size={19} /></Button>
        </div>
        {detail.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading entity…</div>
          : detail.isError ? <div className="inline-error" role="alert">{detail.error.message}</div>
            : (
              <div className="entity-detail-body">
                {detail.data.description && <p className="entity-detail-description">{detail.data.description}</p>}
                <div className="entity-detail-stats">
                  <div><b>{detail.data.email_count.toLocaleString()}</b><span>emails</span></div>
                  <div><b>{detail.data.unread_count.toLocaleString()}</b><span>unread</span></div>
                  <div><b>{dateLabel(detail.data.last_email_at)}</b><span>latest email</span></div>
                </div>
                {detail.data.aliases.length > 0 && <div className="entity-detail-section"><h3>Also known as</h3><div className="email-detail-tags">{detail.data.aliases.map((alias) => <span className="email-tag" key={alias}>{alias}</span>)}</div></div>}
                {detail.data.top_senders.length > 0 && <div className="entity-detail-section"><h3><Mail size={13} /> Main senders</h3><ul className="entity-detail-list">{detail.data.top_senders.map((sender) => <li key={sender.email}><Link to={`/emails?sender=${encodeURIComponent(sender.email)}`}><span><b>{sender.name || sender.email}</b>{sender.name && <small>{sender.email}</small>}</span><em>{sender.email_count.toLocaleString()}</em></Link></li>)}</ul></div>}
                {detail.data.categories.length > 0 && <div className="entity-detail-section"><h3><Tag size={13} /> Categories</h3><div className="email-detail-tags">{detail.data.categories.map((item) => <Link className="email-tag email-tag-category" key={item.name} to={`/emails?entity=${entityId}&category=${encodeURIComponent(item.name)}`}>{item.name} · {item.email_count}</Link>)}</div></div>}
                {detail.data.document_types.length > 0 && <div className="entity-detail-section"><h3>Documents</h3><div className="email-detail-tags">{detail.data.document_types.map((item) => <Link className="email-tag" key={item.name} to={`/emails?entity=${entityId}&document_type=${encodeURIComponent(item.name)}`}>{item.name} · {item.email_count}</Link>)}</div></div>}
                <Link className="button button-primary entity-detail-cta" to={`/emails?entity=${entityId}`}><Inbox size={15} /> View all {detail.data.email_count.toLocaleString()} emails <ArrowUpRight size={14} /></Link>
              </div>
            )}
      </section>
    </div>
  )
}

function ReviewQueue({ candidates }: { candidates: KnowledgeCandidate[] }) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(true)
  const review = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: 'create' | 'merge' | 'reject' }) => api.reviewCandidate(id, decision),
    onSuccess: () => {
      for (const key of ['entity-candidates', 'entities', 'knowledge-summary', 'email']) void queryClient.invalidateQueries({ queryKey: [key] })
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
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState('')
  const [type, setType] = useState('all')
  const [sort, setSort] = useState('emails')
  const selected = Number(params.get('open')) || null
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

  function open(id: number | null) {
    setParams((old) => { const next = new URLSearchParams(old); if (id) next.set('open', String(id)); else next.delete('open'); return next }, { replace: true })
  }

  return (
    <div className="email-explorer entities-page">
      <div className="email-explorer-heading">
        <div><span className="eyebrow"><span className="eyebrow-mark" /> WHO YOUR EMAIL IS ABOUT</span><h1>Entities</h1><p>Companies, brands, people, services, and organizations the AI found in your emails.</p></div>
        {!demoMode && entities.data && <div className="email-result-total"><b>{items.length.toLocaleString()}</b><span>{items.length === 1 ? 'entity' : 'entities'}</span></div>}
      </div>

      {!demoMode && (candidates.data?.length ?? 0) > 0 && <ReviewQueue candidates={candidates.data!} />}

      {!demoMode && items.length > 0 && <div className="entities-toolbar">
        <label className="archive-explorer-search"><Search size={17} /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search entities or other names" aria-label="Search entities" />{query && <Button type="button" onClick={() => setQuery('')}>Clear</Button>}</label>
        <MaterialSelect value={sort} onValueChange={setSort} ariaLabel="Sort entities" className="email-filter-select" options={sortOptions} />
      </div>}
      {!demoMode && typeCounts.length > 1 && <div className="knowledge-section-tabs entity-type-filter" aria-label="Filter by type">
        {[['all', items.length] as const, ...typeCounts].map(([value, count]) => <Button key={value} type="button" size="sm" variant={type === value ? 'solid' : 'outline'} color={type === value ? 'primary' : 'secondary'} aria-pressed={type === value} onClick={() => setType(value)} className="knowledge-section-tab">{value === 'all' ? 'All types' : typeLabel(value)}<span>{count}</span></Button>)}
      </div>}

      {demoMode ? <div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore entities</b><span>Demo preview data stays separate from the real email archive.</span></div>
        : entities.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading entities…</div>
          : entities.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load entities</b><span>{entities.error.message}</span></div>
            : visible.length === 0 ? <div className="email-explorer-empty"><UsersRound size={24} /><b>{items.length ? 'No entities match these filters' : 'No entities found yet'}</b><span>{items.length ? 'Try another search or type.' : 'Entities appear after emails are analyzed with Gemini.'}</span></div>
              : <section className="archive-explorer-grid" aria-label="Entities">
                {visible.map((item) => {
                  const Icon = typeIcons[item.entity_type] ?? Globe
                  return (
                    <Button key={item.id} className="archive-explorer-card entity-card" onClick={() => open(item.id)}>
                      <span className="archive-explorer-card-icon"><Icon size={18} /></span>
                      <span className="archive-explorer-card-main">
                        <b title={item.name}>{item.name}</b>
                        <small>{typeLabel(item.entity_type)} · {item.email_count.toLocaleString()} {item.email_count === 1 ? 'email' : 'emails'}{item.unread_count ? ` · ${item.unread_count.toLocaleString()} unread` : ''}</small>
                        {item.aliases.length > 0 && <small className="entity-card-aliases" title={item.aliases.join(', ')}>Also: {item.aliases.join(', ')}</small>}
                      </span>
                      <ArrowUpRight size={16} className="archive-explorer-card-arrow" />
                    </Button>
                  )
                })}
              </section>}
      {selected !== null && <EntityDetailPanel entityId={selected} onClose={() => open(null)} />}
    </div>
  )
}
