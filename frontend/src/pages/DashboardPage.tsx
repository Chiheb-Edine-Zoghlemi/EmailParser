import { Button, Input } from '@material-tailwind/react'
import { useOutletContext } from 'react-router-dom'
import { Activity, ArrowRight, ArrowUpRight, Archive, BadgeCheck, CircleAlert, Clock3, FileCheck2, Inbox, MailCheck, Search, ShieldAlert, ShieldCheck, Sparkles, Tag, TrendingUp, Zap } from 'lucide-react'
import { DashboardSkeleton } from '../components/dashboard/DashboardSkeleton'
import { StatCard } from '../components/dashboard/StatCard'
import type { AppOutletContext } from '../types/appContext'

const categoryColors = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)', 'var(--chart-5)', 'var(--chart-6)']

function number(value: number) {
  return new Intl.NumberFormat().format(value)
}

function formatDate(value: string | null | undefined) {
  if (!value) return 'Not yet synced'
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

export function DashboardPage() {
  const { dashboard, data, demoMode, gmailStatus, connectGmail, syncGmail } = useOutletContext<AppOutletContext>()
  const stats = data?.stats

  if (!demoMode && dashboard.isPending) return <DashboardSkeleton />
  if (!demoMode && dashboard.isError) {
    return (
      <section className="page-error" role="alert">
        <div className="error-icon"><CircleAlert size={22} /></div>
        <h1>We couldn’t load your dashboard</h1>
        <p>Check that the local MailPilot API is running, then try again.</p>
        <Button className="button button-primary" onClick={() => void dashboard.refetch()}>Try again <ArrowRight size={15} /></Button>
      </section>
    )
  }
  if (!stats) return null

  const hasArchive = stats.total_emails > 0
  const categories = data?.categories ?? []
  const maxCategory = Math.max(1, ...categories.map((category) => category.total_emails))
  const activeJob = data?.latest_job
  const connectionJobRunning = activeJob?.job_type === 'gmail_oauth' && ['queued', 'running'].includes(activeJob.status)
  const syncJobRunning = ['gmail_sync', 'gmail_sync_continue', 'gmail_full_sync'].includes(activeJob?.job_type ?? '') && ['queued', 'running'].includes(activeJob?.status ?? '')

  return (
    <div className="dashboard-page">
      <div className="page-heading-row">
        <div>
          <div className="eyebrow"><span className="eyebrow-mark" /> YOUR MAIL, MADE CLEAR</div>
          <h1>Good {new Date().getHours() < 12 ? 'morning' : new Date().getHours() < 18 ? 'afternoon' : 'evening'}.</h1>
          <p className="page-subtitle">Here’s the latest from your personal email archive.</p>
        </div>
        <div className="sync-stamp"><span className="sync-indicator" /><span><b>{data?.latest_job?.status === 'running' ? 'Sync in progress' : 'Last sync'}</b><small>{formatDate(data?.last_successful_sync_at)}</small></span></div>
      </div>

      <section className="global-search-card" aria-label="Archive search">
        <div className="search-card-icon"><Search size={19} /></div>
        <div className="search-card-copy"><strong>Find anything in your email</strong><span>Search by sender, subject, topic, document, or a question.</span></div>
        <div className="global-search-input"><Search size={17} /><Input aria-label="Search the email archive" placeholder={hasArchive ? 'Search your archive…' : 'Search will be available when your archive is connected'} disabled /><kbd>⌘ K</kbd></div>
        <span className="search-phase">PHASE 4</span>
      </section>

      {!hasArchive && !demoMode && (
        <section className="connect-card">
          <div className="connect-art" aria-hidden="true">
            <div className="connect-orbit orbit-one" /><div className="connect-orbit orbit-two" />
            <div className="connect-mail"><Inbox size={27} /></div>
            <div className="connect-spark spark-one"><Sparkles size={14} /></div>
            <div className="connect-spark spark-two"><Zap size={13} /></div>
          </div>
          <div className="connect-copy">
            <span className="connect-kicker">YOUR PRIVATE EMAIL INTELLIGENCE</span>
            <h2>{gmailStatus?.connected ? 'Gmail is connected.' : 'Your archive starts here.'}</h2>
            <p>{gmailStatus?.connected
              ? `Connected to ${gmailStatus.account_email ?? 'your Gmail account'}. Start a read-only sync to build your local archive.`
              : 'Connect Gmail to bring your email into one organized space. Your archive runs locally; optional Gemini analysis can be enabled on your terms.'}</p>
            <div className="connect-actions">
              {gmailStatus?.connected ? (
                <Button className="button button-primary" onClick={() => syncGmail.mutate(false)} disabled={syncGmail.isPending || syncJobRunning}>
                  {syncJobRunning ? 'Syncing…' : syncGmail.isPending ? 'Starting sync…' : 'Sync Gmail'} <ArrowRight size={15} />
                </Button>
              ) : (
                <Button className="button button-primary" onClick={() => connectGmail.mutate()} disabled={!gmailStatus?.credentials_configured || connectGmail.isPending || connectionJobRunning} title={!gmailStatus?.credentials_configured ? 'Add your Google OAuth client JSON under credentials/ first' : undefined}>
                  {connectionJobRunning ? 'Finish sign-in…' : connectGmail.isPending ? 'Opening sign-in…' : 'Connect Gmail'} <ArrowRight size={15} />
                </Button>
              )}
              <span>{gmailStatus?.connected ? (syncJobRunning ? `Syncing ${number(activeJob?.completed_items ?? 0)} emails` : 'Read-only access') : connectionJobRunning ? 'Complete Google sign-in in your browser' : gmailStatus?.credentials_configured ? 'Google sign-in opens in your browser' : 'Add Google OAuth JSON in credentials/ to enable connection'}</span>
            </div>
            {(connectGmail.isError || syncGmail.isError) && <div className="inline-error" role="alert">{connectGmail.error?.message ?? syncGmail.error?.message}</div>}
            {activeJob?.status === 'failed' && <div className="inline-error" role="alert">{activeJob.message ?? 'The background job failed.'}</div>}
          </div>
          <div className="connect-steps">
            <div className="connect-step connect-step-done"><span><ShieldAlert size={15} /></span><div><b>Private by default</b><small>Your data stays on this device</small></div><BadgeCheck size={15} /></div>
            <div className="connect-step"><span>01</span><div><b>Connect your inbox</b><small>Read-only access to start</small></div></div>
            <div className="connect-step"><span>02</span><div><b>Build your archive</b><small>Sync and classify on your terms</small></div></div>
          </div>
        </section>
      )}

      <div className="section-heading">
        <div><h2>Archive at a glance</h2><p>A quick read on what’s in your mailbox.</p></div>
        <span className={`data-source-tag ${demoMode ? 'data-source-demo' : ''}`}><span />{demoMode ? 'DEMO SNAPSHOT' : 'LIVE LOCAL DATA'}</span>
      </div>
      <section className="stats-grid" aria-label="Archive statistics">
        <StatCard label="Total emails" value={number(stats.total_emails)} detail={stats.inbox_emails ? `${number(stats.inbox_emails)} in inbox` : 'Across your archive'} icon={Archive} tone="violet" />
        <StatCard label="Unread" value={number(stats.unread_emails)} detail="Need a first look" icon={MailCheck} tone="blue" />
        <StatCard label="Important" value={number(stats.important_emails)} detail="Marked by intelligence" icon={Zap} tone="amber" />
        <StatCard label="Documents" value={number(stats.document_emails)} detail="Receipts, bookings & more" icon={FileCheck2} tone="green" />
        <StatCard label="Needs action" value={number(stats.emails_requiring_action)} detail="Awaiting your response" icon={CircleAlert} tone="rose" />
      </section>

      <div className="dashboard-columns">
        <section className="panel attention-panel">
          <div className="panel-heading"><div><div className="panel-title-icon attention-title-icon"><Zap size={16} /></div><div><h2>Attention center</h2><p>What may need you next</p></div></div><Button className="subtle-link" disabled>Open inbox <ArrowUpRight size={14} /></Button></div>
          {stats.emails_requiring_action > 0 ? (
            <div className="attention-summary"><div className="attention-number">{number(stats.emails_requiring_action)}</div><div><strong>emails may need a response</strong><span>Priority ranking becomes available after AI analysis.</span></div><span className="attention-pulse" /></div>
          ) : (
            <div className="panel-empty"><div className="empty-illustration"><Clock3 size={19} /></div><strong>{hasArchive ? 'You’re all caught up' : 'Your inbox is ready when you are'}</strong><span>{hasArchive ? 'Emails that need attention will appear here.' : 'Priority items and upcoming deadlines will appear here.'}</span></div>
          )}
          <div className="attention-footer"><span><Activity size={14} /> Priority and urgency are tracked separately</span><span className="phase-chip">PHASE 3</span></div>
        </section>

        <section className="panel category-panel">
          <div className="panel-heading"><div><div className="panel-title-icon category-title-icon"><Tag size={16} /></div><div><h2>Categories</h2><p>How your archive is organized</p></div></div><Button className="subtle-link" disabled>Explore <ArrowUpRight size={14} /></Button></div>
          {categories.length ? (
            <div className="category-list">
              {categories.slice(0, 5).map((category, index) => (
                <div className="category-row" key={category.id}>
                  <span className="category-color" style={{ background: categoryColors[index % categoryColors.length] }} />
                  <span className="category-name">{category.name}</span>
                  <div className="category-meter"><span style={{ width: `${Math.max(4, category.total_emails / maxCategory * 100)}%`, background: categoryColors[index % categoryColors.length] }} /></div>
                  <b className="category-total">{number(category.total_emails)}</b>
                  <span className="category-unread">{category.unread_emails ? `${category.unread_emails} unread` : '—'}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="panel-empty compact"><div className="empty-illustration"><Tag size={18} /></div><strong>No categories yet</strong><span>Categories will take shape as your emails are analyzed.</span></div>
          )}
          <div className="panel-footnote"><span>{number(stats.unclassified_emails)} unclassified</span><span className="coverage-label"><span>{stats.classification_coverage}%</span> classified</span></div>
        </section>
      </div>

      <div className="dashboard-columns lower-columns">
        <section className="panel cleanup-panel">
          <div className="panel-heading"><div><div className="panel-title-icon cleanup-title-icon"><Sparkles size={16} /></div><div><h2>Cleanup opportunities</h2><p>Safe, reviewable ways to reduce noise</p></div></div><span className="review-required"><ShieldAlert size={13} /> REVIEW FIRST</span></div>
          {stats.cleanup_proposals ? (
            <div className="cleanup-summary"><div className="cleanup-count">{stats.cleanup_proposals}</div><div><strong>groups ready for your review</strong><span>Nothing is changed without your approval.</span></div><Button className="round-arrow" aria-label="View cleanup proposals" disabled><ArrowRight size={16} /></Button></div>
          ) : (
            <div className="cleanup-empty"><div className="cleanup-check"><BadgeCheck size={19} /></div><div><strong>No recommendations yet</strong><span>Cleanup suggestions will be grouped here for your review.</span></div>
            </div>
          )}
          <div className="protected-note"><ShieldCheck size={14} /><span>Important, financial, and legal email stays protected.</span></div>
        </section>

        <section className="panel sync-panel">
          <div className="panel-heading"><div><div className="panel-title-icon sync-title-icon"><TrendingUp size={16} /></div><div><h2>Archive health</h2><p>Sync and classification progress</p></div></div><span className="phase-chip">FOUNDATION</span></div>
          <div className="health-row"><span>Classification coverage</span><b>{stats.classification_coverage}%</b></div>
          <div className="health-track"><span style={{ width: `${Math.min(100, stats.classification_coverage)}%` }} /></div>
          <div className="health-details"><span><span className="health-dot health-green" />{number(stats.total_emails - stats.unclassified_emails)} classified</span><span><span className="health-dot health-amber" />{number(stats.unclassified_emails)} to review</span></div>
          <div className="sync-job-row"><span className="sync-job-icon"><Inbox size={15} /></span><span><b>{data?.latest_job?.job_type ?? 'Gmail sync'}</b><small>{data?.latest_job ? `${data.latest_job.status} · ${number(data.latest_job.completed_items)} processed${data.latest_job.failed_items ? ` · ${number(data.latest_job.failed_items)} failed` : ''}` : 'Not connected yet'}</small></span><span className="sync-job-status">{data?.latest_job?.status === 'completed' ? 'DONE' : data?.latest_job?.status === 'failed' ? 'FAILED' : data?.latest_job?.status === 'running' ? 'RUNNING' : 'PENDING'}</span></div>
        </section>
      </div>

      <div className="dashboard-bottom-note"><div><span className="local-status-dot" /> Your data lives on this device</div><span>AI processing will be optional and transparent.</span></div>
    </div>
  )
}
