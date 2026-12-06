import { Button } from '@material-tailwind/react'
import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Download, ExternalLink, File, ImageOff, Images, LoaderCircle, MailOpen, Paperclip, ShieldCheck, UsersRound, X } from 'lucide-react'
import { api, attachmentUrl } from '../../services/api'
import type { EmailListItem } from '../../types/dashboard'

/** Opened in a new tab; everything else downloads. Matches the backend's safe list. */
const PREVIEWABLE = new Set(['application/pdf', 'image/png', 'image/jpeg', 'image/gif', 'image/webp', 'text/plain'])

function fileSize(bytes: number | null) {
  if (!bytes) return 'Size unknown'
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export function formatDate(value: string | null) {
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
  // Our head always comes first, so the security policy applies before any of
  // the email's own markup (whose <head> may be missing, late, or malformed;
  // `<head` alone would also match <header>). Browsers merge the email's
  // later <html>/<head>/<body> tags into this document.
  return `<!doctype html><html><head>${safetyHead}</head><body>${html}</body></html>`
}

function faviconUrl(email: string) {
  const domain = email.split('@').pop()?.trim().toLowerCase() || ''
  if (!domain || domain === 'localhost' || /^\d{1,3}(?:\.\d{1,3}){3}$/.test(domain)) return null
  if (!/^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/.test(domain)) return null
  return `https://${domain}/favicon.ico`
}

export function SenderAvatar({ name, email, large = false }: { name: string | null; email: string; large?: boolean }) {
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

export function EmailRow({ email, onOpen }: { email: EmailListItem; onOpen: () => void }) {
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

export function EmailDetailPanel({ emailId, onClose }: { emailId: number; onClose: () => void }) {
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
  // Images shown inside the body are not files; list only real attachments.
  const files = (detail.data?.attachments ?? []).filter((item) => !item.is_inline)

  return (
    <div className="email-detail-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="email-detail-panel" role="dialog" aria-modal="true" aria-label="Email details">
        <div className="email-detail-heading"><div><h2>{detail.data?.subject || (detail.isError ? 'Email unavailable' : 'Loading email')}</h2></div><Button className="icon-button" onClick={onClose} aria-label="Close email details"><X size={19} /></Button></div>
        {detail.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading message...</div> : detail.isError ? <div className="inline-error" role="alert">{detail.error.message}</div> : detail.data && (
          <>
            <div className="email-detail-meta">
              <SenderAvatar name={detail.data.sender_name} email={detail.data.sender_email} large />
              <div className="gmail-sender-copy"><b>{detail.data.sender_name || detail.data.sender_email || 'Unknown sender'}</b><span>{detail.data.sender_email}</span>{detail.data.recipient && <small>to {detail.data.recipient}</small>}</div>
              <time>{formatDate(detail.data.received_at)}</time>
            </div>
            {detail.data.gmail_labels.length > 0 && <div className="email-gmail-labels" aria-label="Gmail labels">{detail.data.gmail_labels.map((label) => <span className="gmail-label" key={label}>{label.replaceAll('_', ' ').toLowerCase()}</span>)}</div>}
            {(detail.data.main_category || detail.data.document_type) && <div className="email-detail-tags">{detail.data.main_category && <span className="email-tag email-tag-category">{detail.data.main_category}</span>}{detail.data.document_type && <span className="email-tag">{detail.data.document_type}</span>}{detail.data.requires_action && <span className="email-tag email-tag-action">Action needed</span>}</div>}
            {detail.data.entities.length > 0 && <div className="email-detail-tags email-detail-entities" aria-label="Entities in this email"><UsersRound size={13} />{detail.data.entities.map((entity) => <Link key={entity.id} className="email-tag email-tag-entity" to={`/entities/${entity.id}`} title={entity.entity_type}>{entity.name}</Link>)}</div>}
            {(detail.data.summary || detail.data.reasoning) && <div className="email-reasoning"><b>Summary</b><p>{detail.data.summary || detail.data.reasoning}</p>{detail.data.summary && detail.data.reasoning && <small className="email-reasoning-why">Why it was scored this way: {detail.data.reasoning}</small>}{detail.data.recommendation && <small>Suggested next step: {detail.data.recommendation}</small>}</div>}
            {detail.data.body_html && remoteImages && <div className={`email-image-bar ${showImages ? 'email-image-bar-on' : ''}`} role="status">
              {showImages ? <Images size={14} /> : <ImageOff size={14} />}
              <span>{showImages ? 'Remote images are shown. The sender can see that this email was opened.' : 'Remote images are hidden. They can tell the sender you opened this email.'}</span>
              <Button type="button" className="button button-secondary" onClick={() => setShowImages((value) => !value)}>{showImages ? 'Hide images' : 'Show images'}</Button>
            </div>}
            {detail.data.body_html ? <iframe key={showImages ? 'images' : 'no-images'} className="email-body-frame" title="Email message content" sandbox="" referrerPolicy="no-referrer" srcDoc={documentHtml} /> : <article className="email-body">{detail.data.body_text || 'No message body was stored for this email.'}</article>}
            {files.length > 0 && <section className="email-attachments"><h3><Paperclip size={14} /> {files.length === 1 ? 'Attachment' : `${files.length} attachments`}</h3>{files.map((item) => (
              <div key={item.id}>
                <File size={16} />
                <span>{item.filename || 'Unnamed attachment'}<small>{fileSize(item.size_bytes)}{item.mime_type ? ` · ${item.mime_type}` : ''}</small></span>
                {PREVIEWABLE.has((item.mime_type ?? '').toLowerCase()) && <a className="button button-secondary" href={attachmentUrl(detail.data.id, item.id)} target="_blank" rel="noopener noreferrer"><ExternalLink size={13} /> Open</a>}
                <a className="button button-secondary" href={attachmentUrl(detail.data.id, item.id, true)} download={item.filename || true}><Download size={13} /> Download</a>
              </div>
            ))}<small className="email-attachments-note">Files are fetched from Gmail when you open them; they are not stored in the archive.</small></section>}
            {detail.data.classification_history.length > 0 && <details className="email-history"><summary>Classification history ({detail.data.classification_history.length})</summary>{detail.data.classification_history.map((item) => <div key={item.id}><b>{item.main_category || 'Unclassified'}</b><time>{formatDate(item.created_at)}</time><span>Importance {item.importance_score} · urgency {item.urgency_score}{item.ai_model ? ` · ${item.ai_model}` : ''}</span></div>)}</details>}
            <div className="email-detail-privacy"><ShieldCheck size={14} /> Message content stays sandboxed and remote images load only when you ask. Sender icons still load from the sender’s website. Opening the email makes no Gmail changes.</div>
          </>
        )}
      </section>
    </div>
  )
}
