import { Button, Input } from '@material-tailwind/react'
import { MaterialSelect } from '../components/ui/MaterialSelect'
import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useSearchParams, useOutletContext } from 'react-router-dom'
import { AlertCircle, ArrowDown, ArrowUp, ChevronLeft, ChevronRight, File, ImageOff, Images, Inbox, LoaderCircle, MailOpen, Paperclip, Search, ShieldCheck, UsersRound, X } from 'lucide-react'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { EmailListItem } from '../types/dashboard'

const PAGE_SIZE = 25

function formatDate(value: string | null) {
  if (!value) return 'Date unavailable'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Date unavailable'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

/** Remote images and CSS backgrounds can be tracking pixels; they only load after the user asks. */
const REMOTE_IMAGE_PATTERN = /<img\b[^>]*\bsrc\s*=\s*["']?\s*(?:https?:)?\/\/|url\(\s*["']?\s*(?:https?:)?\/\/|\bbackground\s*=\s*["']?\s*(?:https?:)?\/\//i

function hasRemoteImages(html: string) {
  return REMOTE_IMAGE_PATTERN.test(html)
}

function emailHtmlDocument(html: string, allowRemoteImages = false) {
  // Inline images are stored as data: URIs, so they always show.
  const imageSources = allowRemoteImages ? 'https: http: data: cid:' : 'data: cid:'
  const safetyHead = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${imageSources}; style-src 'unsafe-inline'; font-src data:; form-action 'none'; base-uri https://mail.google.com"><base href="https://mail.google.com/"><style>html,body{min-height:100%;box-sizing:border-box}body{margin:0;padding:20px;color:#202124;background:#fff;font:14px Arial,sans-serif;line-height:1.55;overflow-wrap:anywhere}img{max-width:100%;height:auto}table{max-width:100%}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>`
  if (/<head[^>]*>/i.test(html)) return html.replace(/<head[^>]*>/i, (head) => `${head}${safetyHead}`)
  return `<!doctype html><html><head>${safetyHead}</head><body>${html}</body></html>`
}

function faviconUrl(email: string) {
  const domain = email.split('@').pop()?.trim().toLowerCase() || ''
  if (!domain || domain === 'localhost' || /^\d{1,3}(?:\.\d{1,3}){3}$/.test(domain)) return null
  if (!/^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(domain)) return null
  return `https://${domain}/favicon.ico`
}

function SenderAvatar({ name, email, large = false }: { name: string | null; email: string; large?: boolean }) {
  const [imageFailed, setImageFailed] = useState(false)
  useEffect(() => setImageFailed(false), [email])
  const imageUrl = faviconUrl(email)
  const label = name || email.split('@')[0] || '?'
  const initials = label.split(/\s+/).filter(Boolean).slice(0, 2).map((word) => Array.from(word)[0]).join('').toUpperCase()
  return (
    <span className={`sender-avatar ${large ? 'sender-avatar-large' : ''}`} aria-hidden="true">
      {imageUrl && !imageFailed ? <img src={imageUrl} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setImageFailed(true)} /> : initials}
    </span>
  )
}

function EmailRow({ email, onOpen }: { email: EmailListItem; onOpen: () => void }) {
  const sender = email.sender_name || email.sender_email || 'Unknown sender'
  return (
    <Button className={`email-row ${email.is_read ? '' : 'email-row-unread'}`} onClick={onOpen}>
      <span className="email-row-status" aria-label={email.is_read ? 'Read' : 'Unread'}>{email.is_read ? <MailOpen size={15} /> : <span />}</span>
      <SenderAvatar name={email.sender_name} email={email.sender_email} />
      <span className="email-row-main">
        <span className="email-row-top"><b>{sender}</b><time>{formatDate(email.received_at)}</time></span>
        <span className="email-row-subject">{email.subject}</span>
        <span className="email-row-preview">{email.preview || 'No message preview available.'}</span>
        <span className="email-row-tags">
          {email.main_category && <span className="email-tag email-tag-category">{email.main_category}</span>}
          {email.document_type && <span className="email-tag">{email.document_type}</span>}
          {email.requires_action && <span className="email-tag email-tag-action">Action needed</span>}
          {email.requires_reply && <span className="email-tag">Reply</span>}
          {email.has_attachments && <span className="email-attachment-indicator" title="Has attachments"><Paperclip size={12} /></span>}
          {email.keywords.slice(0, 3).map((keyword) => <span className="email-tag" key={keyword}>{keyword}</span>)}
        </span>
      </span>
      <span className="email-row-scores" title={`Importance ${email.importance_score}; urgency ${email.urgency_score}`}>
        <span><b>{email.importance_score}</b><small>IMP</small></span>
        <span><b>{email.urgency_score}</b><small>URG</small></span>
      </span>
    </Button>
  )
}

function EmailDetailPanel({ emailId, onClose }: { emailId: number; onClose: () => void }) {
  const detail = useQuery({ queryKey: ['email', emailId], queryFn: ({ signal }) => api.emailDetail(emailId, signal) })
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])
  // Remote images stay blocked until asked for, separately for each email.
  const [showImages, setShowImages] = useState(false)
  useEffect(() => setShowImages(false), [emailId])
  const bodyHtml = detail.data?.body_html ?? ''
  const remoteImages = useMemo(() => hasRemoteImages(bodyHtml), [bodyHtml])
  const documentHtml = useMemo(() => emailHtmlDocument(bodyHtml, showImages), [bodyHtml, showImages])

  return (
    <div className="email-detail-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="email-detail-panel" role="dialog" aria-modal="true" aria-label="Email details">
        <div className="email-detail-heading"><div><span className="eyebrow"><span className="eyebrow-mark" /> LOCAL EMAIL</span><h2>{detail.data?.subject || (detail.isError ? 'Email unavailable' : 'Loading email')}</h2></div><Button className="icon-button" onClick={onClose} aria-label="Close email details"><X size={19} /></Button></div>
        {detail.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading message...</div> : detail.isError ? <div className="inline-error" role="alert">{detail.error.message}</div> : detail.data && (
          <>
            <div className="email-detail-meta">
              <SenderAvatar name={detail.data.sender_name} email={detail.data.sender_email} large />
              <div className="gmail-sender-copy"><b>{detail.data.sender_name || detail.data.sender_email || 'Unknown sender'}</b><span>{detail.data.sender_email}</span>{detail.data.recipient && <small>to {detail.data.recipient}</small>}</div>
              <time>{formatDate(detail.data.received_at)}</time>
            </div>
            {detail.data.gmail_labels.length > 0 && <div className="email-gmail-labels" aria-label="Gmail labels">{detail.data.gmail_labels.map((label) => <span className="gmail-label" key={label}>{label.replaceAll('_', ' ').toLowerCase()}</span>)}</div>}
            {(detail.data.main_category || detail.data.document_type) && <div className="email-detail-tags">{detail.data.main_category && <span className="email-tag email-tag-category">{detail.data.main_category}</span>}{detail.data.document_type && <span className="email-tag">{detail.data.document_type}</span>}{detail.data.requires_action && <span className="email-tag email-tag-action">Action needed</span>}</div>}
            {detail.data.entities.length > 0 && <div className="email-detail-tags email-detail-entities" aria-label="Entities in this email"><UsersRound size={13} />{detail.data.entities.map((entity) => <Link key={entity.id} className="email-tag email-tag-entity" to={`/entities?open=${entity.id}`} title={entity.entity_type}>{entity.name}</Link>)}</div>}
            {(detail.data.summary || detail.data.reasoning) && <div className="email-reasoning"><b>Summary</b><p>{detail.data.summary || detail.data.reasoning}</p>{detail.data.summary && detail.data.reasoning && <small className="email-reasoning-why">Why it was scored this way: {detail.data.reasoning}</small>}{detail.data.recommendation && <small>Suggested next step: {detail.data.recommendation}</small>}</div>}
            {detail.data.body_html && remoteImages && <div className={`email-image-bar ${showImages ? 'email-image-bar-on' : ''}`} role="status">
              {showImages ? <Images size={14} /> : <ImageOff size={14} />}
              <span>{showImages ? 'Remote images are shown. The sender can see that this email was opened.' : 'Remote images are hidden. They can tell the sender you opened this email.'}</span>
              <Button type="button" className="button button-secondary" onClick={() => setShowImages((value) => !value)}>{showImages ? 'Hide images' : 'Show images'}</Button>
            </div>}
            {detail.data.body_html ? <iframe key={showImages ? 'images' : 'no-images'} className="email-body-frame" title="Email message content" sandbox="" referrerPolicy="no-referrer" srcDoc={documentHtml} /> : <article className="email-body">{detail.data.body_text || 'No message body was stored for this email.'}</article>}
            {detail.data.attachments.length > 0 && <section className="email-attachments"><h3><Paperclip size={14} /> Attachments</h3>{detail.data.attachments.map((item, index) => <div key={`${item.filename}-${index}`}><File size={14} /><span>{item.filename || 'Unnamed attachment'}</span><small>{item.mime_type || 'File'}{item.size_bytes ? ` · ${Math.ceil(item.size_bytes / 1024)} KB` : ''}</small></div>)}</section>}
            {detail.data.classification_history.length > 0 && <details className="email-history"><summary>Classification history ({detail.data.classification_history.length})</summary>{detail.data.classification_history.map((item) => <div key={item.id}><b>{item.main_category || 'Unclassified'}</b><time>{formatDate(item.created_at)}</time><span>Importance {item.importance_score} · urgency {item.urgency_score}{item.ai_model ? ` · ${item.ai_model}` : ''}</span></div>)}</details>}
            <div className="email-detail-privacy"><ShieldCheck size={14} /> Message content stays sandboxed and remote images load only when you ask. Sender icons still load from the sender’s website. Opening the email makes no Gmail changes.</div>
          </>
        )}
      </section>
    </div>
  )
}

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
    setParams(next)
  }

  function clearEntity() {
    setParams((old) => { const next = new URLSearchParams(old); next.delete('entity'); next.delete('page'); return next })
  }

  return (
    <div className="email-explorer">
      <div className="email-explorer-heading"><div><span className="eyebrow"><span className="eyebrow-mark" /> LOCAL SEARCH & EXPLORATION</span><h1>{priority ? 'Priority inbox' : 'All emails'}</h1><p>{priority ? 'Messages with an importance score of 70 or higher, ranked by importance.' : 'Search and filter messages in your local Gmail archive.'}</p></div>{results.data && <div className="email-result-total"><b>{results.data.total.toLocaleString()}</b><span>messages</span></div>}</div>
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
        <span>Emails about <Link to={`/entities?open=${entityId}`}><b>{entity.data?.name ?? (entity.isError ? 'an unknown entity' : '…')}</b></Link>{entity.data && <small> · {entity.data.entity_type}</small>}</span>
        <Button type="button" className="icon-button" onClick={clearEntity} aria-label="Show emails about any entity"><X size={15} /></Button>
      </div>}
      {demoMode ? <div className="email-explorer-empty"><Inbox size={24} /><b>Connect a local archive to explore emails</b><span>Demo preview data stays separate from the real email archive.</span></div> : results.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Searching local archive...</div> : results.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load emails</b><span>{results.error.message}</span></div> : results.data.items.length === 0 ? <div className="email-explorer-empty"><Inbox size={24} /><b>{results.data.total ? 'No messages match these filters' : 'Your local archive is empty'}</b><span>{results.data.total ? 'Adjust the filters or clear your search.' : 'Connect Gmail in Settings and start a sync to populate this archive.'}</span></div> : (
        <section className="email-list" aria-label="Email results">
          <div className="email-list-toolbar"><span>Showing {((page - 1) * PAGE_SIZE) + 1} - {Math.min(page * PAGE_SIZE, results.data.total)} of {results.data.total.toLocaleString()}</span><span>Messages are stored locally</span></div>
          {results.data.items.map((email) => <EmailRow key={email.id} email={email} onOpen={() => setSelectedEmail(email.id)} />)}
          <div className="email-pagination"><Button className="button button-secondary" disabled={page <= 1} onClick={() => setParams((old) => { const next = new URLSearchParams(old); next.set('page', String(page - 1)); return next })}><ChevronLeft size={14} /> Previous</Button><span>Page {page} of {totalPages}</span><Button className="button button-secondary" disabled={page >= totalPages} onClick={() => setParams((old) => { const next = new URLSearchParams(old); next.set('page', String(page + 1)); return next })}>Next <ChevronRight size={14} /></Button></div>
        </section>
      )}
      {selectedEmail !== null && <EmailDetailPanel emailId={selectedEmail} onClose={closeEmailDetails} />}
      {priority && <div className="email-explorer-note"><ArrowUp size={13} /><ArrowDown size={13} /> Priority is determined by the independent importance score. Urgency remains visible per message.</div>}
    </div>
  )
}
