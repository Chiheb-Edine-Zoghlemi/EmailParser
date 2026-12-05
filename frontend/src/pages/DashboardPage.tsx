import { useState } from 'react'
import { Button } from '@material-tailwind/react'
import { useQuery } from '@tanstack/react-query'
import { Link, useOutletContext } from 'react-router-dom'
import { Archive, ArrowRight, ArrowUpRight, CircleAlert, FileCheck2, Lightbulb, LoaderCircle, Mail, MailOpen, Paperclip, ShieldCheck, Sparkles, Zap } from 'lucide-react'
import { DashboardSkeleton } from '../components/dashboard/DashboardSkeleton'
import { StatCard } from '../components/dashboard/StatCard'
import { EmailDetailPanel, SenderAvatar } from '../components/email/EmailParts'
import { entityTypeIcon } from '../components/entities/entityTypes'
import { JobProgress } from '../components/ui/JobProgress'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { EmailListItem } from '../types/dashboard'

const categoryColors = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)', 'var(--chart-5)', 'var(--chart-6)']
const IMPORT_JOBS = ['gmail_sync', 'gmail_sync_continue', 'gmail_full_sync']
const PREVIEW_SIZE = 5

function number(value: number) {
  return new Intl.NumberFormat().format(value)
}

function formatDate(value: string | null | undefined) {
  if (!value) return null
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

/** "14:05" today, "Mon" this week, "12 Nov" otherwise. */
function shortDate(value: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const now = new Date()
  if (date.toDateString() === now.toDateString()) return new Intl.DateTimeFormat(undefined, { timeStyle: 'short' }).format(date)
  if (now.getTime() - date.getTime() < 6 * 86_400_000) return new Intl.DateTimeFormat(undefined, { weekday: 'short' }).format(date)
  return new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' }).format(date)
}

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
}

/** The single most useful thing to do next, from connecting Gmail to organizing labels. */
function NextStep() {
  const { data, demoMode, gmailStatus, connectGmail, syncGmail } = useOutletContext<AppOutletContext>()
  const stats = data?.stats
  const job = data?.latest_job
  const running = !!job && ['queued', 'running'].includes(job.status)
  if (demoMode || !stats) return null

  if (running && job && (IMPORT_JOBS.includes(job.job_type) || job.job_type === 'ai_classification')) {
    return (
      <section className="next-step">
        <div className="next-step-copy"><h2>{job.job_type === 'ai_classification' ? 'Analyzing your emails' : 'Importing your emails'}</h2><p>You can keep using MailPilot while this runs. Pause it any time in Settings.</p></div>
        <JobProgress job={job} startingMessage="Starting…" label="Progress" completedLabel={job.job_type === 'ai_classification' ? 'analyzed' : 'imported'} />
      </section>
    )
  }

  const errors = (connectGmail.isError || syncGmail.isError) && <div className="inline-error" role="alert">{connectGmail.error?.message ?? syncGmail.error?.message}</div>
  if (!gmailStatus?.connected) {
    const connecting = job?.job_type === 'gmail_oauth' && running
    return (
      <section className="next-step">
        <span className="next-step-icon"><Mail size={18} /></span>
        <div className="next-step-copy">
          <h2>Connect Gmail to get started</h2>
          <p>{gmailStatus?.credentials_configured ? 'Sign in with Google in your browser. MailPilot only asks for read access. You can add more accounts later.' : 'Place your Google OAuth client file at credentials/credentials.json, then connect.'}</p>
          {errors}
        </div>
        <Button className="button button-primary" onClick={() => connectGmail.mutate()} disabled={!gmailStatus?.credentials_configured || connectGmail.isPending || connecting}>
          {connecting ? 'Finish signing in…' : connectGmail.isPending ? 'Opening Google…' : 'Connect Gmail'} <ArrowRight size={15} />
        </Button>
      </section>
    )
  }
  if (stats.total_emails === 0) {
    return (
      <section className="next-step">
        <span className="next-step-icon"><Archive size={18} /></span>
        <div className="next-step-copy"><h2>Import your emails</h2><p>Copy your mailbox into this private archive.</p>{errors}</div>
        <Button className="button button-primary" onClick={() => syncGmail.mutate(false)} disabled={syncGmail.isPending || running}>{syncGmail.isPending ? 'Starting…' : 'Import emails'} <ArrowRight size={15} /></Button>
      </section>
    )
  }
  if (stats.unclassified_emails > 0) {
    return (
      <section className="next-step">
        <span className="next-step-icon"><Sparkles size={18} /></span>
        <div className="next-step-copy"><h2>{number(stats.unclassified_emails)} emails are waiting for analysis</h2><p>Analysis adds summaries, categories, keywords, documents, and entities.</p></div>
        <Link className="button button-primary" to="/settings">Start analysis <ArrowRight size={15} /></Link>
      </section>
    )
  }
  if (stats.pending_knowledge_reviews > 0) {
    return (
      <section className="next-step">
        <span className="next-step-icon"><Lightbulb size={18} /></span>
        <div className="next-step-copy"><h2>{number(stats.pending_knowledge_reviews)} new labels to organize</h2><p>Group them into your categories, keywords, document types, and entities.</p></div>
        <Link className="button button-secondary" to="/knowledge">Open Knowledge center <ArrowRight size={15} /></Link>
      </section>
    )
  }
  return null
}

/** A short list of real emails; each opens in place. */
function EmailPreview({ title, subtitle, filters, viewAll, empty, score, onOpen }: {
  title: string
  subtitle: string
  filters: Record<string, string | number | boolean>
  viewAll: string
  empty: string
  score: 'urgency' | 'importance'
  onOpen: (emailId: number) => void
}) {
  const { demoMode } = useOutletContext<AppOutletContext>()
  const emails = useQuery({
    queryKey: ['emails', 'overview', filters],
    queryFn: ({ signal }) => api.searchEmails({ ...filters, page: 1, page_size: PREVIEW_SIZE }, signal),
    enabled: !demoMode,
  })
  const items: EmailListItem[] = emails.data?.items ?? []
  return (
    <section className="panel">
      <div className="panel-heading">
        <div><h2>{title}</h2><p>{subtitle}</p></div>
        {(emails.data?.total ?? 0) > 0 && <Link className="subtle-link" to={viewAll}>View all {number(emails.data!.total)} <ArrowUpRight size={14} /></Link>}
      </div>
      {emails.isPending && !demoMode ? <div className="panel-empty"><LoaderCircle size={18} className="spin" /></div>
        : items.length === 0 ? <div className="panel-empty"><strong>{empty}</strong><span>{demoMode ? 'Sample data has no individual emails.' : 'Analyzed emails appear here.'}</span></div>
          : <ul className="preview-list">
            {items.map((email) => (
              <li key={email.id}>
                <button type="button" className={`preview-row ${email.is_read ? '' : 'preview-row-unread'}`} onClick={() => onOpen(email.id)}>
                  <SenderAvatar name={email.sender_name} email={email.sender_email} />
                  <span className="preview-copy">
                    <span className="preview-subject">{email.subject}</span>
                    <span className="preview-meta">{email.sender_name || email.sender_email}{email.main_category ? ` · ${email.main_category}` : ''}{email.has_attachments ? <> · <Paperclip size={11} /></> : null}</span>
                  </span>
                  <span className="preview-side">
                    <time>{shortDate(email.received_at)}</time>
                    <span className={`preview-score preview-score-${score}`} title={score === 'urgency' ? 'Urgency' : 'Importance'}>{score === 'urgency' ? email.urgency_score : email.importance_score}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>}
    </section>
  )
}

function TopEntities() {
  const { demoMode } = useOutletContext<AppOutletContext>()
  const entities = useQuery({ queryKey: ['entities'], queryFn: ({ signal }) => api.entities(signal), enabled: !demoMode })
  const items = (entities.data?.items ?? []).filter((item) => item.email_count > 0).slice(0, 6)
  return (
    <section className="panel">
      <div className="panel-heading"><div><h2>Who emails you most</h2><p>Companies, people, and services by email count</p></div>{items.length > 0 && <Link className="subtle-link" to="/entities">All entities <ArrowUpRight size={14} /></Link>}</div>
      {items.length === 0 ? <div className="panel-empty"><strong>No entities yet</strong><span>They appear once emails are analyzed.</span></div>
        : <ul className="entity-preview-list">
          {items.map((item) => {
            const Icon = entityTypeIcon(item.entity_type)
            return (
              <li key={item.id}>
                <Link to={`/entities/${item.id}`} className="entity-preview">
                  <span className="entity-preview-icon"><Icon size={15} /></span>
                  <span className="entity-preview-name">{item.name}</span>
                  <span className="entity-preview-count">{number(item.email_count)}{item.unread_count ? <small> · {number(item.unread_count)} unread</small> : null}</span>
                </Link>
              </li>
            )
          })}
        </ul>}
    </section>
  )
}

export function DashboardPage() {
  const { dashboard, data, demoMode, accounts, accountId } = useOutletContext<AppOutletContext>()
  const [openEmail, setOpenEmail] = useState<number | null>(null)
  const stats = data?.stats

  if (!demoMode && dashboard.isPending) return <DashboardSkeleton />
  if (!demoMode && dashboard.isError) {
    return (
      <section className="page-error" role="alert">
        <div className="error-icon"><CircleAlert size={22} /></div>
        <h1>We couldn’t load your overview</h1>
        <p>Check that the local MailPilot API is running, then try again.</p>
        <Button className="button button-primary" onClick={() => void dashboard.refetch()}>Try again</Button>
      </section>
    )
  }
  if (!stats) return null

  const hasArchive = stats.total_emails > 0
  const categories = data?.categories ?? []
  const maxCategory = Math.max(1, ...categories.map((category) => category.total_emails))
  const lastImport = formatDate(data?.last_successful_sync_at)
  const analyzed = Math.max(0, stats.total_emails - stats.unclassified_emails)
  const scope = accountId === null ? null : accounts.find((account) => account.id === accountId)

  return (
    <div className="dashboard-page">
      <div className="page-heading-row">
        <div>
          <h1>{greeting()}</h1>
          <p className="page-subtitle">{hasArchive ? `${number(stats.total_emails)} emails${lastImport ? ` · last import ${lastImport}` : ''}` : 'Your private email archive, organized by AI.'}</p>
        </div>
        {accounts.length > 0 && <span className="scope-chip" title="Change this in the sidebar"><span className="local-status-dot" /> {scope ? scope.email : accounts.length > 1 ? `All ${accounts.length} accounts` : accounts[0].email}</span>}
      </div>

      <NextStep />

      <section className="stats-grid" aria-label="Archive statistics">
        <StatCard to="/emails" label="All emails" value={number(stats.total_emails)} detail={stats.inbox_emails ? `${number(stats.inbox_emails)} in inbox` : 'In your archive'} icon={Archive} tone="neutral" />
        <StatCard to="/emails?unread=true" label="Unread" value={number(stats.unread_emails)} detail="Not opened yet" icon={MailOpen} tone="blue" />
        <StatCard to="/priority" label="Important" value={number(stats.important_emails)} detail="Importance 70 or more" icon={Zap} tone="amber" />
        <StatCard to="/emails?requires_action=true&sort=urgency" label="Needs action" value={number(stats.emails_requiring_action)} detail="Most urgent first" icon={CircleAlert} tone="rose" />
        <StatCard to="/documents" label="Documents" value={number(stats.document_emails)} detail="With real attachments" icon={FileCheck2} tone="green" />
      </section>

      <div className="dashboard-columns">
        <EmailPreview title="Needs your attention" subtitle="Asks you to act or reply, most urgent first" filters={{ requires_action: true, sort: 'urgency' }} viewAll="/emails?requires_action=true&sort=urgency" empty="You’re all caught up" score="urgency" onOpen={setOpenEmail} />
        <EmailPreview title="Most important" subtitle="Importance 70 or more" filters={{ min_importance: 70, sort: 'importance' }} viewAll="/priority" empty="Nothing important right now" score="importance" onOpen={setOpenEmail} />

        <section className="panel">
          <div className="panel-heading"><div><h2>Categories</h2><p>Where your email comes from</p></div>{categories.length > 0 && <Link className="subtle-link" to="/categories">All categories <ArrowUpRight size={14} /></Link>}</div>
          {categories.length ? (
            <div className="category-list">
              {categories.slice(0, 6).map((category, index) => (
                <Link className="category-row" key={category.id} to={`/emails?category=${encodeURIComponent(category.name)}`}>
                  <span className="category-color" style={{ background: categoryColors[index % categoryColors.length] }} />
                  <span className="category-name">{category.name}</span>
                  <span className="category-meter"><span style={{ width: `${Math.max(3, category.total_emails / maxCategory * 100)}%`, background: categoryColors[index % categoryColors.length] }} /></span>
                  <b className="category-total">{number(category.total_emails)}</b>
                </Link>
              ))}
            </div>
          ) : (
            <div className="panel-empty"><strong>No categories yet</strong><span>Categories appear once emails are analyzed.</span></div>
          )}
        </section>

        <TopEntities />
      </div>

      <div className="dashboard-columns dashboard-columns-3">
        {accountId === null && accounts.length > 1 && (
          <section className="panel">
            <div className="panel-heading"><div><h2>Accounts</h2><p>Emails per connected mailbox</p></div><Link className="subtle-link" to="/settings">Manage <ArrowUpRight size={14} /></Link></div>
            <ul className="account-summary-list">
              {accounts.map((account) => (
                <li key={account.id}>
                  <span className="account-avatar" aria-hidden="true">{account.email.charAt(0).toUpperCase()}</span>
                  <span className="account-summary-copy"><b>{account.email}</b><small>{account.last_successful_sync_at ? `Imported ${shortDate(account.last_successful_sync_at)}` : 'Not imported yet'}{account.resume_available ? ' · unfinished' : ''}</small></span>
                  <span className="account-summary-count">{number(account.email_count)}{account.unread_count ? <small>{number(account.unread_count)} unread</small> : null}</span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="panel">
          <div className="panel-heading"><div><h2>Analysis</h2><p>How much the AI has read</p></div><Link className="subtle-link" to="/settings">Settings <ArrowUpRight size={14} /></Link></div>
          <div className="coverage">
            <div className="coverage-figure"><b>{stats.classification_coverage}%</b><span>analyzed</span></div>
            <div className="coverage-track" role="progressbar" aria-label="Analysis coverage" aria-valuemin={0} aria-valuemax={100} aria-valuenow={stats.classification_coverage}><span style={{ width: `${Math.min(100, stats.classification_coverage)}%` }} /></div>
            <div className="coverage-details"><span>{number(analyzed)} analyzed</span><span>{number(stats.unclassified_emails)} waiting</span></div>
          </div>
          {stats.pending_knowledge_reviews > 0 && <Link className="coverage-note" to="/knowledge"><Lightbulb size={13} /> {number(stats.pending_knowledge_reviews)} new labels to organize</Link>}
        </section>

        <section className="panel">
          <div className="panel-heading"><div><h2>Cleanup</h2><p>Old promotions you could archive</p></div><Link className="subtle-link" to="/cleanup">Open <ArrowUpRight size={14} /></Link></div>
          {stats.cleanup_proposals ? (
            <Link className="attention-summary" to="/cleanup"><span className="attention-number attention-number-neutral">{number(stats.cleanup_proposals)}</span><span><strong>{stats.cleanup_proposals === 1 ? 'group is' : 'groups are'} ready for review</strong><small>Nothing changes in Gmail until you approve.</small></span><ArrowRight size={16} /></Link>
          ) : (
            <div className="panel-empty"><strong>No suggestions right now</strong><span>Run a scan in Cleanup to find old, read promotions.</span></div>
          )}
        </section>
      </div>

      <p className="dashboard-bottom-note"><ShieldCheck size={13} /> Your emails stay on this device. Only the text of emails you analyze is sent to Gemini.</p>
      {openEmail !== null && <EmailDetailPanel emailId={openEmail} onClose={() => setOpenEmail(null)} />}
    </div>
  )
}
