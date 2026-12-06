import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import { Button, Input } from '@material-tailwind/react'
import { AlertCircle, ArrowLeft, ChevronLeft, ChevronRight, FileText, FolderKanban, Hash, Inbox, LoaderCircle, Mail, Paperclip, RefreshCw, Search, Sparkles, X } from 'lucide-react'
import { entityTypeIcon, entityTypeLabel, relationshipLabels } from '../components/entities/entityTypes'
import { EmailDetailPanel, EmailRow, SenderAvatar, formatDate } from '../components/email/EmailParts'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { EntityDetail, NamedCount } from '../types/dashboard'

const PAGE_SIZE = 20
const VIEWS = ['emails', 'senders', 'categories', 'documents', 'keywords'] as const
type View = typeof VIEWS[number]
/** URL parameters that filter the Emails view. */
const EMAIL_FILTERS = ['q', 'sender', 'category', 'document_type', 'keyword', 'unread', 'has_attachments', 'sort', 'page'] as const

function dateOnly(value: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function emails(count: number) {
  return `${count.toLocaleString()} ${count === 1 ? 'email' : 'emails'}`
}

function CountList({ items, onPick, empty }: { items: NamedCount[]; onPick: (name: string) => void; empty: string }) {
  const max = Math.max(1, ...items.map((item) => item.email_count))
  if (items.length === 0) return <div className="entity-view-empty">{empty}</div>
  return (
    <ul className="entity-count-list">
      {items.map((item) => (
        <li key={item.name}>
          <button type="button" onClick={() => onPick(item.name)}>
            <span className="entity-count-name">{item.name}</span>
            <span className="entity-count-bar" aria-hidden="true"><span style={{ width: `${Math.max(4, (item.email_count / max) * 100)}%` }} /></span>
            <span className="entity-count-value">{emails(item.email_count)}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}

function RecapCard({ entity, geminiReady }: { entity: EntityDetail; geminiReady: boolean }) {
  const queryClient = useQueryClient()
  const refresh = useMutation({
    mutationFn: () => api.refreshEntityRecap(entity.id),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['entity', entity.id] }),
  })
  // Write the recap the first time an entity is opened; later refreshes are manual.
  const requested = useRef<number | null>(null)
  useEffect(() => {
    if (!entity.recap && entity.email_count > 0 && geminiReady && requested.current !== entity.id) {
      requested.current = entity.id
      refresh.mutate()
    }
  }, [entity.id, entity.recap, entity.email_count, geminiReady, refresh])

  const recap = entity.recap
  return (
    <section className="entity-recap" aria-label="Why you get these emails">
      <div className="entity-recap-heading">
        <span className="knowledge-panel-icon"><Sparkles size={16} /></span>
        <h2>Why you get these emails</h2>
        {recap && geminiReady && <Button type="button" variant="ghost" color="secondary" size="sm" onClick={() => refresh.mutate()} disabled={refresh.isPending}><RefreshCw size={13} className={refresh.isPending ? 'spin' : ''} /> {recap.stale ? 'Update' : 'Refresh'}</Button>}
      </div>
      {refresh.isPending && !recap ? <p className="entity-recap-status"><LoaderCircle size={14} className="spin" /> Reading {emails(entity.email_count)} to write a recap…</p>
        : recap ? (
          <>
            <p className="entity-recap-summary">{recap.summary}</p>
            {recap.reasons.length > 0 && <ul className="entity-recap-reasons">{recap.reasons.map((reason, index) => <li key={`${reason.kind}-${index}`}><span className={`entity-reason-kind entity-reason-${reason.kind}`}>{relationshipLabels[reason.kind] ?? reason.kind}</span>{reason.detail}</li>)}</ul>}
            <small className="entity-recap-meta">Based on {emails(recap.email_count)}{recap.generated_at ? ` · written ${dateOnly(recap.generated_at)}` : ''}{recap.stale ? ` · ${emails(Math.max(0, entity.email_count - recap.email_count))} newer since then` : ''}</small>
          </>
        ) : !geminiReady ? <p className="entity-recap-status">Set GEMINI_API_KEY and GEMINI_MODEL to get a recap of this relationship.</p>
          : entity.email_count === 0 ? <p className="entity-recap-status">There are no emails to summarize yet.</p>
            : <p className="entity-recap-status">No recap yet.</p>}
      {refresh.isError && <div className="inline-error" role="alert">{refresh.error.message} <Button type="button" variant="ghost" size="sm" onClick={() => refresh.mutate()}>Try again</Button></div>}
    </section>
  )
}

export function EntityPage() {
  const { entityId } = useParams()
  const id = Number(entityId)
  const { demoMode } = useOutletContext<AppOutletContext>()
  const [params, setParams] = useSearchParams()
  const view: View = (VIEWS as readonly string[]).includes(params.get('view') ?? '') ? params.get('view') as View : 'emails'
  const [query, setQuery] = useState(params.get('q') ?? '')
  const [selectedEmail, setSelectedEmail] = useState<number | null>(null)
  useEffect(() => setQuery(params.get('q') ?? ''), [params])

  const detail = useQuery({ queryKey: ['entity', id], queryFn: ({ signal }) => api.entity(id, signal), enabled: !demoMode && id > 0 })
  const settings = useQuery({ queryKey: ['settings-status'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode })
  const geminiReady = !!settings.data?.gemini_configured && !!settings.data?.gemini_model

  const page = Number(params.get('page') || 1)
  const filters = {
    entity: id,
    q: params.get('q') || undefined,
    sender: params.get('sender') || undefined,
    category: params.get('category') || undefined,
    document_type: params.get('document_type') || undefined,
    keyword: params.get('keyword') || undefined,
    unread: params.has('unread') ? params.get('unread') === 'true' : undefined,
    has_attachments: params.has('has_attachments') ? params.get('has_attachments') === 'true' : undefined,
    sort: params.get('sort') || 'importance',
    page,
    page_size: PAGE_SIZE,
  }
  const results = useQuery({
    queryKey: ['emails', 'entity', filters],
    queryFn: ({ signal }) => api.searchEmails(filters, signal),
    enabled: !demoMode && id > 0 && view === 'emails',
  })
  const totalPages = Math.max(1, Math.ceil((results.data?.total ?? 0) / PAGE_SIZE))
  const activeFilters = EMAIL_FILTERS.filter((key) => key !== 'sort' && key !== 'page' && params.has(key))

  function update(changes: Record<string, string | null>) {
    setParams((old) => {
      const next = new URLSearchParams(old)
      for (const [key, value] of Object.entries(changes)) {
        if (value === null || value === '') next.delete(key)
        else next.set(key, value)
      }
      if (!('page' in changes)) next.delete('page')
      return next
    })
  }

  function showEmails(filter: Record<string, string>) {
    const next = new URLSearchParams()
    next.set('view', 'emails')
    for (const [key, value] of Object.entries(filter)) next.set(key, value)
    setParams(next)
  }

  function selectView(next: View) {
    update({ view: next === 'emails' ? null : next })
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = VIEWS[(index + (event.key === 'ArrowRight' ? 1 : VIEWS.length - 1)) % VIEWS.length]
    selectView(next)
    document.getElementById(`entity-tab-${next}`)?.focus()
  }

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    update({ q: query.trim() || null })
  }

  const entity = detail.data
  const counts: Record<View, number | undefined> = {
    emails: entity?.email_count,
    senders: entity?.senders.length,
    categories: entity?.categories.length,
    documents: entity?.documents.length,
    keywords: entity?.keywords.length,
  }
  const viewLabels: Record<View, string> = { emails: 'Emails', senders: 'Senders', categories: 'Categories', documents: 'Documents', keywords: 'Keywords' }
  const senderOptions = useMemo(() => [{ value: '', label: 'Any sender' }, ...(entity?.senders ?? []).map((item) => ({ value: item.email, label: item.name ? `${item.name} (${item.email})` : item.email }))], [entity])
  const categoryOptions = useMemo(() => [{ value: '', label: 'Any category' }, ...(entity?.categories ?? []).map((item) => ({ value: item.name, label: item.name }))], [entity])

  if (demoMode) return <div className="email-explorer"><div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore entities</b></div></div>
  if (!(id > 0)) return <div className="email-explorer"><div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Unknown entity</b><Link to="/entities">Back to all entities</Link></div></div>

  const Icon = entityTypeIcon(entity?.entity_type ?? 'other')
  return (
    <div className="email-explorer entity-page">
      <Link className="subtle-link entity-back-link" to="/entities"><ArrowLeft size={13} /> All entities</Link>
      {detail.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading entity…</div>
        : detail.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load this entity</b><span>{detail.error.message}</span></div>
          : entity && <>
            <header className="entity-header">
              <span className="entity-icon entity-icon-large"><Icon size={22} /></span>
              <div className="entity-header-copy">
                <span className="eyebrow">{entityTypeLabel(entity.entity_type)}</span>
                <h1>{entity.name}</h1>
                {entity.description && <p>{entity.description}</p>}
                {entity.aliases.length > 0 && <p className="entity-aliases">Also known as {entity.aliases.join(', ')}</p>}
              </div>
            </header>
            <div className="entity-stats">
              <div><b>{entity.email_count.toLocaleString()}</b><span>emails</span></div>
              <div><b>{entity.unread_count.toLocaleString()}</b><span>unread</span></div>
              <div><b>{entity.sender_count.toLocaleString()}</b><span>{entity.sender_count === 1 ? 'sender' : 'senders'}</span></div>
              <div><b>{dateOnly(entity.first_email_at)}</b><span>first email</span></div>
              <div><b>{dateOnly(entity.last_email_at)}</b><span>latest email</span></div>
            </div>

            <RecapCard key={entity.id} entity={entity} geminiReady={geminiReady} />

            <div className="knowledge-tabs" role="tablist" aria-label="Entity views">
              {VIEWS.map((item, index) => (
                <button key={item} id={`entity-tab-${item}`} type="button" role="tab" aria-selected={view === item} aria-controls="entity-tabpanel" tabIndex={view === item ? 0 : -1} className={`knowledge-tab ${view === item ? 'knowledge-tab-active' : ''}`} onClick={() => selectView(item)} onKeyDown={(event) => onTabKeyDown(event, index)}>
                  {viewLabels[item]}<span>{counts[item]?.toLocaleString() ?? '—'}</span>
                </button>
              ))}
            </div>

            <div id="entity-tabpanel" role="tabpanel" aria-labelledby={`entity-tab-${view}`}>
              {view === 'emails' && <>
                <form className="email-filter-panel entity-email-filters" onSubmit={submitSearch}>
                  <div className="email-query-field"><Search size={16} /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={`Search emails about ${entity.name}`} aria-label="Search this entity's emails" /><Button className="button button-primary" type="submit">Search</Button></div>
                  <div className="email-filter-row">
                    <MaterialSelect value={params.get('sender') ?? ''} onValueChange={(value) => update({ sender: value || null })} ariaLabel="Filter by sender" className="email-filter-select" options={senderOptions} />
                    <MaterialSelect value={params.get('category') ?? ''} onValueChange={(value) => update({ category: value || null })} ariaLabel="Filter by category" className="email-filter-select" options={categoryOptions} />
                    <MaterialSelect value={params.get('unread') ?? ''} onValueChange={(value) => update({ unread: value || null })} ariaLabel="Read status" className="email-filter-select" options={[{ value: '', label: 'Any read status' }, { value: 'true', label: 'Unread' }, { value: 'false', label: 'Read' }]} />
                    <MaterialSelect value={params.get('has_attachments') ?? ''} onValueChange={(value) => update({ has_attachments: value || null })} ariaLabel="Attachment filter" className="email-filter-select" options={[{ value: '', label: 'Any attachments' }, { value: 'true', label: 'Has attachments' }, { value: 'false', label: 'No attachments' }]} />
                    <MaterialSelect value={params.get('sort') ?? 'importance'} onValueChange={(value) => update({ sort: value === 'importance' ? null : value })} ariaLabel="Sort emails" className="email-filter-select" options={[{ value: 'importance', label: 'Most important' }, { value: 'urgency', label: 'Most urgent' }, { value: 'newest', label: 'Newest first' }, { value: 'oldest', label: 'Oldest first' }]} />
                  </div>
                </form>
                {activeFilters.length > 0 && <div className="entity-active-filters">
                  {activeFilters.map((key) => <span key={key} className="email-tag">{key.replace('_', ' ')}: {params.get(key)}<button type="button" aria-label={`Remove the ${key.replace('_', ' ')} filter`} onClick={() => update({ [key]: null })}><X size={11} /></button></span>)}
                  <button type="button" className="subtle-link" onClick={() => setParams(new URLSearchParams())}>Clear all</button>
                </div>}
                {results.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading emails…</div>
                  : results.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load emails</b><span>{results.error.message}</span></div>
                    : results.data.items.length === 0 ? <div className="email-explorer-empty"><Inbox size={24} /><b>No emails match these filters</b></div>
                      : <section className="email-list" aria-label={`Emails about ${entity.name}`}>
                        <div className="email-list-toolbar"><span>Showing {((page - 1) * PAGE_SIZE) + 1} - {Math.min(page * PAGE_SIZE, results.data.total)} of {results.data.total.toLocaleString()}</span></div>
                        {results.data.items.map((email) => <EmailRow key={email.id} email={email} onOpen={() => setSelectedEmail(email.id)} />)}
                        {totalPages > 1 && <div className="email-pagination"><Button className="button button-secondary" disabled={page <= 1} onClick={() => update({ page: String(page - 1) })}><ChevronLeft size={14} /> Previous</Button><span>Page {page} of {totalPages}</span><Button className="button button-secondary" disabled={page >= totalPages} onClick={() => update({ page: String(page + 1) })}>Next <ChevronRight size={14} /></Button></div>}
                      </section>}
              </>}

              {view === 'senders' && (entity.senders.length === 0 ? <div className="entity-view-empty">No senders yet.</div> : (
                <ul className="entity-sender-list">
                  {entity.senders.map((sender) => (
                    <li key={sender.email}>
                      <button type="button" onClick={() => showEmails({ sender: sender.email })}>
                        <SenderAvatar name={sender.name} email={sender.email} />
                        <span className="entity-sender-copy"><b>{sender.name || sender.email}</b>{sender.name && <small>{sender.email}</small>}</span>
                        <span className={`entity-sender-role ${sender.sends_as_entity ? 'entity-sender-role-own' : ''}`} title={sender.sends_as_entity ? `Sends email as ${entity.name}` : `Sends email that mentions ${entity.name}`}>{sender.sends_as_entity ? `Sends as ${entity.name}` : 'Mentions it'}</span>
                        <span className="entity-sender-count">{emails(sender.email_count)}<small>latest {dateOnly(sender.last_email_at)}</small></span>
                      </button>
                    </li>
                  ))}
                </ul>
              ))}

              {view === 'categories' && <CountList items={entity.categories} onPick={(name) => showEmails({ category: name })} empty="No analyzed emails with a category yet." />}

              {view === 'documents' && (entity.documents.length === 0 ? <div className="entity-view-empty"><FileText size={18} /> No documents with attachments yet.</div> : <>
                <div className="entity-doc-types" aria-label="Document types">
                  {entity.document_types.map((item) => <button type="button" key={item.name} className="knowledge-label-chip knowledge-label-name" onClick={() => showEmails({ document_type: item.name, has_attachments: 'true' })}>{item.name}<small>{item.email_count.toLocaleString()}</small></button>)}
                </div>
                <ul className="entity-document-list">
                  {entity.documents.map((document) => (
                    <li key={document.email_id}>
                      <button type="button" onClick={() => setSelectedEmail(document.email_id)}>
                        <span className="entity-document-icon"><FileText size={16} /></span>
                        <span className="entity-document-copy"><b>{document.subject}</b><small><Paperclip size={11} /> {document.attachments.join(', ') || 'Attachment'}</small></span>
                        <span className="email-tag">{document.document_type}</span>
                        <time>{formatDate(document.received_at)}</time>
                      </button>
                    </li>
                  ))}
                </ul>
                {entity.documents.length === 100 && <p className="entity-view-note">Showing the 100 newest documents. Filter the Emails view by document type to see the rest.</p>}
              </>)}

              {view === 'keywords' && (entity.keywords.length === 0 ? <div className="entity-view-empty"><Hash size={18} /> No keywords yet.</div> : (
                <div className="entity-keyword-cloud">
                  {entity.keywords.map((item) => <button type="button" key={item.name} className="knowledge-label-chip knowledge-label-name" onClick={() => showEmails({ keyword: item.name })}>{item.name}<small>{item.email_count.toLocaleString()}</small></button>)}
                </div>
              ))}
            </div>

            <div className="entity-footnote"><Mail size={13} /> Senders marked “Sends as {entity.name}” send on its behalf; the others mention it. <FolderKanban size={13} /> Category and keyword names come from your Knowledge center.</div>
          </>}
      {selectedEmail !== null && <EmailDetailPanel emailId={selectedEmail} onClose={() => setSelectedEmail(null)} />}
    </div>
  )
}
