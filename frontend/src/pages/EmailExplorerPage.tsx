import { Button, Input } from '@material-tailwind/react'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { MultiSelect } from '../components/ui/MultiSelect'
import { useEffect, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useSearchParams, useOutletContext } from 'react-router-dom'
import { AlertCircle, ChevronLeft, ChevronRight, Inbox, LoaderCircle, Search, UsersRound, X } from 'lucide-react'
import { EmailDetailPanel, EmailRow } from '../components/email/EmailParts'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'

const PAGE_SIZE = 25

export function EmailExplorerPage() {
  const location = useLocation()
  const { demoMode } = useOutletContext<AppOutletContext>()
  const [params, setParams] = useSearchParams()
  const priority = location.pathname === '/priority'
  const [query, setQuery] = useState(params.get('q') || '')
  const [sender, setSender] = useState(params.get('sender') || '')
  const [category, setCategory] = useState<string[]>(params.getAll('category'))
  const [keyword, setKeyword] = useState<string[]>(params.getAll('keyword'))
  const [documentType, setDocumentType] = useState<string[]>(params.getAll('document_type'))
  const [unread, setUnread] = useState(params.get('unread') || '')
  const [attachmentFilter, setAttachmentFilter] = useState(params.get('has_attachments') || '')
  const [sort, setSort] = useState(params.get('sort') || (priority ? 'importance' : 'newest'))
  const page = Math.max(1, Math.floor(Number(params.get('page')) || 1))
  const [selectedEmail, setSelectedEmail] = useState<number | null>(() => Number(params.get('open')) || null)
  const entityId = Number(params.get('entity')) || null
  const entity = useQuery({
    queryKey: ['entity', entityId],
    queryFn: ({ signal }) => api.entity(entityId!, signal),
    enabled: !demoMode && entityId !== null,
  })

  useEffect(() => {
    setQuery(params.get('q') || '')
    setSender(params.get('sender') || '')
    setCategory(params.getAll('category'))
    setKeyword(params.getAll('keyword'))
    setDocumentType(params.getAll('document_type'))
    setUnread(params.get('unread') || '')
    setAttachmentFilter(params.get('has_attachments') || '')
    setSort(params.get('sort') || (priority ? 'importance' : 'newest'))
    setSelectedEmail(Number(params.get('open')) || null)
  }, [params, priority])
  // The pick lists offer the values the AI extracted from this account's emails.
  const facets = useQuery({ queryKey: ['email-facets'], queryFn: ({ signal }) => api.emailFacets(signal), enabled: !demoMode, staleTime: 60_000 })
  const facetOptions = (items: { name: string; email_count: number }[] | undefined) => (items ?? []).map((item) => ({ value: item.name, count: item.email_count }))

  function closeEmailDetails() {
    setSelectedEmail(null)
    setParams((old) => { const next = new URLSearchParams(old); next.delete('open'); return next }, { replace: true })
  }

  const filters = {
    q: params.get('q') || undefined,
    sender: params.get('sender') || undefined,
    category: params.getAll('category'),
    keyword: params.getAll('keyword'),
    document_type: params.getAll('document_type'),
    entity: entityId ?? undefined,
    unread: params.has('unread') ? params.get('unread') === 'true' : undefined,
    has_attachments: params.has('has_attachments') ? params.get('has_attachments') === 'true' : undefined,
    requires_action: params.get('requires_action') === 'true' ? true : undefined,
    min_importance: priority ? 70 : undefined,
    sort: params.get('sort') || (priority ? 'importance' : 'newest'),
    page,
    page_size: PAGE_SIZE,
  }
  const results = useQuery({
    queryKey: ['emails', location.pathname, filters],
    queryFn: ({ signal }) => api.searchEmails(filters, signal),
    enabled: !demoMode,
  })
  const totalPages = Math.max(1, Math.ceil((results.data?.total || 0) / PAGE_SIZE))
  useEffect(() => {
    // Fewer results than before (new filters, cleanup): go to the last page that exists.
    if (results.data && page > totalPages) setParams((old) => { const next = new URLSearchParams(old); if (totalPages > 1) next.set('page', String(totalPages)); else next.delete('page'); return next }, { replace: true })
  }, [results.data, page, totalPages, setParams])

  function buildParams(changes: Partial<{ category: string[]; keyword: string[]; documentType: string[]; unread: string; attachments: string; sort: string }> = {}) {
    const next = new URLSearchParams()
    if (query.trim()) next.set('q', query.trim())
    if (sender.trim()) next.set('sender', sender.trim())
    for (const value of changes.category ?? category) next.append('category', value)
    for (const value of changes.keyword ?? keyword) next.append('keyword', value)
    for (const value of changes.documentType ?? documentType) next.append('document_type', value)
    const read = changes.unread ?? unread
    const attachments = changes.attachments ?? attachmentFilter
    const order = changes.sort ?? sort
    if (read) next.set('unread', read)
    if (attachments) next.set('has_attachments', attachments)
    if (order !== (priority ? 'importance' : 'newest')) next.set('sort', order)
    if (entityId) next.set('entity', String(entityId))
    if (needsAction) next.set('requires_action', 'true')
    return next
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    setParams(buildParams())
  }

  // Pick lists and selects apply at once; the text fields wait for Search.
  function applyNow(changes: Parameters<typeof buildParams>[0]) {
    setParams(buildParams(changes))
  }

  function clearParam(...keys: string[]) {
    setParams((old) => { const next = new URLSearchParams(old); for (const key of keys) next.delete(key); next.delete('page'); return next })
  }

  const needsAction = params.get('requires_action') === 'true'
  const filterKeys = ['q', 'sender', 'category', 'keyword', 'document_type', 'unread', 'has_attachments', 'requires_action', 'entity']
  const hasFilters = filterKeys.some((key) => params.has(key))

  return (
    <div className="email-explorer">
      <div className="email-explorer-heading"><div><h1>{priority ? 'Priority inbox' : needsAction ? 'Needs action' : 'All emails'}</h1><p>{priority ? 'Emails with an importance score of 70 or more, most important first.' : needsAction ? 'Emails that ask you to do something or reply.' : 'Search and filter every email in your archive.'}</p></div>{results.data && <div className="email-result-total"><b>{results.data.total.toLocaleString()}</b><span>{results.data.total === 1 ? 'email' : 'emails'}</span></div>}</div>
      {!demoMode && <form className="email-filter-panel" onSubmit={submit}>
        <div className="email-query-field"><Search size={16} /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search subject, sender, or message text" aria-label="Search emails" /><Button className="button button-primary" type="submit">Search</Button></div>
        <div className="email-filter-row">
          <Input value={sender} onChange={(event) => setSender(event.target.value)} placeholder="Sender" aria-label="Filter by sender" />
          <MultiSelect placeholder="Any category" ariaLabel="Categories" options={facetOptions(facets.data?.categories)} loading={facets.isPending} value={category} onChange={(next) => applyNow({ category: next })} />
          <MultiSelect placeholder="Any keyword" ariaLabel="Keywords" options={facetOptions(facets.data?.keywords)} loading={facets.isPending} value={keyword} onChange={(next) => applyNow({ keyword: next })} />
          <MultiSelect placeholder="Any document type" ariaLabel="Document types" options={facetOptions(facets.data?.document_types)} loading={facets.isPending} value={documentType} onChange={(next) => applyNow({ documentType: next })} />
          <MaterialSelect value={unread} onValueChange={(next) => applyNow({ unread: next })} ariaLabel="Read status" className="email-filter-select" options={[{ value: '', label: 'Any read status' }, { value: 'true', label: 'Unread' }, { value: 'false', label: 'Read' }]} />
          <MaterialSelect value={attachmentFilter} onValueChange={(next) => applyNow({ attachments: next })} ariaLabel="Attachment filter" className="email-filter-select" options={[{ value: '', label: 'Any attachments' }, { value: 'true', label: 'Has attachments' }, { value: 'false', label: 'No attachments' }]} />
          <MaterialSelect value={sort} onValueChange={(next) => applyNow({ sort: next })} ariaLabel="Sort emails" className="email-filter-select" options={[{ value: 'newest', label: 'Newest first' }, { value: 'oldest', label: 'Oldest first' }, { value: 'importance', label: 'Importance' }, { value: 'urgency', label: 'Urgency' }]} />
        </div>
      </form>}
      {!demoMode && entityId !== null && <div className="email-entity-filter" role="status">
        <UsersRound size={15} />
        <span>Emails about <Link to={`/entities/${entityId}`}><b>{entity.data?.name ?? (entity.isError ? 'an unknown entity' : '…')}</b></Link>{entity.data && <small> · {entity.data.entity_type}</small>}</span>
        <Button type="button" className="icon-button" onClick={() => clearParam('entity')} aria-label="Show emails about any entity"><X size={15} /></Button>
      </div>}
      {!demoMode && (needsAction || hasFilters) && <div className="active-filters">
        {needsAction && <span className="email-tag email-tag-action">Needs action<button type="button" aria-label="Remove the needs action filter" onClick={() => clearParam('requires_action')}><X size={11} /></button></span>}
        {hasFilters && <button type="button" className="subtle-link" onClick={() => setParams(new URLSearchParams())}>Clear all filters</button>}
      </div>}
      {demoMode ? <div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore emails</b><span>Demo preview data stays separate from the real email archive.</span></div> : results.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Searching local archive...</div> : results.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load emails</b><span>{results.error.message}</span></div> : results.data.items.length === 0 ? <div className="email-explorer-empty"><Inbox size={24} /><b>{hasFilters || priority ? 'No emails match' : 'Your archive is empty'}</b><span>{hasFilters || priority ? 'Try fewer filters or a different search.' : 'Import your emails in Settings to fill your archive.'}</span></div> : (
        <section className="email-list" aria-label="Email results">
          <div className="email-list-toolbar"><span>{((page - 1) * PAGE_SIZE) + 1}–{Math.min(page * PAGE_SIZE, results.data.total)} of {results.data.total.toLocaleString()}</span></div>
          {results.data.items.map((email) => <EmailRow key={email.id} email={email} onOpen={() => setSelectedEmail(email.id)} />)}
          {totalPages > 1 && <div className="email-pagination"><Button className="button button-secondary" disabled={page <= 1} onClick={() => setParams((old) => { const next = new URLSearchParams(old); next.set('page', String(page - 1)); return next })}><ChevronLeft size={14} /> Previous</Button><span>Page {page} of {totalPages}</span><Button className="button button-secondary" disabled={page >= totalPages} onClick={() => setParams((old) => { const next = new URLSearchParams(old); next.set('page', String(page + 1)); return next })}>Next <ChevronRight size={14} /></Button></div>}
        </section>
      )}
      {selectedEmail !== null && <EmailDetailPanel emailId={selectedEmail} onClose={closeEmailDetails} />}
    </div>
  )
}
