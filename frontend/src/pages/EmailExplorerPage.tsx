import { Button, Input } from '@material-tailwind/react'
import { MaterialSelect } from '../components/ui/MaterialSelect'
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
  const [category, setCategory] = useState(params.get('category') || '')
  const [keyword, setKeyword] = useState(params.get('keyword') || '')
  const [documentType, setDocumentType] = useState(params.get('document_type') || '')
  const [unread, setUnread] = useState(params.get('unread') || '')
  const [attachmentFilter, setAttachmentFilter] = useState(params.get('has_attachments') || '')
  const [sort, setSort] = useState(params.get('sort') || (priority ? 'importance' : 'newest'))
  const page = Number(params.get('page') || 1)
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
    setCategory(params.get('category') || '')
    setKeyword(params.get('keyword') || '')
    setDocumentType(params.get('document_type') || '')
    setUnread(params.get('unread') || '')
    setAttachmentFilter(params.get('has_attachments') || '')
    setSelectedEmail(Number(params.get('open')) || null)
  }, [params])

  function closeEmailDetails() {
    setSelectedEmail(null)
    setParams((old) => { const next = new URLSearchParams(old); next.delete('open'); return next }, { replace: true })
  }

  const filters = {
    q: params.get('q') || undefined,
    sender: params.get('sender') || undefined,
    category: params.get('category') || undefined,
    keyword: params.get('keyword') || undefined,
    document_type: params.get('document_type') || undefined,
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

  function submit(event: FormEvent) {
    event.preventDefault()
    const next = new URLSearchParams()
    if (query.trim()) next.set('q', query.trim())
    if (sender.trim()) next.set('sender', sender.trim())
    if (category.trim()) next.set('category', category.trim())
    if (keyword.trim()) next.set('keyword', keyword.trim())
    if (documentType.trim()) next.set('document_type', documentType.trim())
    if (unread) next.set('unread', unread)
    if (attachmentFilter) next.set('has_attachments', attachmentFilter)
    if (sort !== (priority ? 'importance' : 'newest')) next.set('sort', sort)
    if (entityId) next.set('entity', String(entityId))
    if (needsAction) next.set('requires_action', 'true')
    setParams(next)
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
          <Input value={category} onChange={(event) => setCategory(event.target.value)} placeholder="Category" aria-label="Filter by category" />
          <Input value={keyword} onChange={(event) => setKeyword(event.target.value)} placeholder="Keyword" aria-label="Filter by keyword" />
          <Input value={documentType} onChange={(event) => setDocumentType(event.target.value)} placeholder="Document type" aria-label="Filter by document type" />
          <MaterialSelect value={unread} onValueChange={setUnread} ariaLabel="Read status" className="email-filter-select" options={[{ value: '', label: 'Any read status' }, { value: 'true', label: 'Unread' }, { value: 'false', label: 'Read' }]} />
          <MaterialSelect value={attachmentFilter} onValueChange={setAttachmentFilter} ariaLabel="Attachment filter" className="email-filter-select" options={[{ value: '', label: 'Any attachments' }, { value: 'true', label: 'Has attachments' }, { value: 'false', label: 'No attachments' }]} />
          <MaterialSelect value={sort} onValueChange={setSort} ariaLabel="Sort emails" className="email-filter-select" options={[{ value: 'newest', label: 'Newest first' }, { value: 'oldest', label: 'Oldest first' }, { value: 'importance', label: 'Importance' }, { value: 'urgency', label: 'Urgency' }]} />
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
