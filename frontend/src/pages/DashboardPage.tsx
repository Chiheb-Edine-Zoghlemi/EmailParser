import { Button } from '@material-tailwind/react'
import { Link, useOutletContext } from 'react-router-dom'
import { Archive, ArrowRight, ArrowUpRight, CircleAlert, FileCheck2, Lightbulb, Mail, MailOpen, ShieldCheck, Sparkles, Zap } from 'lucide-react'
import { DashboardSkeleton } from '../components/dashboard/DashboardSkeleton'
import { StatCard } from '../components/dashboard/StatCard'
import { JobProgress } from '../components/ui/JobProgress'
import type { AppOutletContext } from '../types/appContext'

const categoryColors = ['var(--chart-1)', 'var(--chart-2)', 'var(--chart-3)', 'var(--chart-4)', 'var(--chart-5)', 'var(--chart-6)']
const IMPORT_JOBS = ['gmail_sync', 'gmail_sync_continue', 'gmail_full_sync']

function number(value: number) {
  return new Intl.NumberFormat().format(value)
}

function formatDate(value: string | null | undefined) {
  if (!value) return null
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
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
          <p>{gmailStatus?.credentials_configured ? 'Sign in with Google in your browser. MailPilot only asks for read access.' : 'Place your Google OAuth client file at credentials/credentials.json, then connect.'}</p>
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
        <div className="next-step-copy"><h2>Import your emails</h2><p>Connected to {gmailStatus.account_email ?? 'Gmail'}. Copy your mailbox into this private archive.</p>{errors}</div>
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
        <div className="next-step-copy"><h2>{number(stats.pending_knowledge_reviews)} new labels to organize</h2><p>Group them into your categories, keywords, and document types.</p></div>
        <Link className="button button-secondary" to="/knowledge">Open Knowledge center <ArrowRight size={15} /></Link>
      </section>
    )
  }
  return null
}

export function DashboardPage() {
  const { dashboard, data, demoMode } = useOutletContext<AppOutletContext>()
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

  return (
    <div className="dashboard-page">
      <div className="page-heading-row">
        <div>
          <h1>{greeting()}</h1>
          <p className="page-subtitle">{hasArchive ? `${number(stats.total_emails)} emails in your archive${lastImport ? ` · last import ${lastImport}` : ''}` : 'Your private email archive, organized by AI.'}</p>
        </div>
      </div>

      <NextStep />

      <section className="stats-grid" aria-label="Archive statistics">
        <StatCard to="/emails" label="All emails" value={number(stats.total_emails)} detail={stats.inbox_emails ? `${number(stats.inbox_emails)} in inbox` : 'In your archive'} icon={Archive} tone="neutral" />
        <StatCard to="/emails?unread=true" label="Unread" value={number(stats.unread_emails)} detail="Not opened yet" icon={MailOpen} tone="blue" />
        <StatCard to="/priority" label="Important" value={number(stats.important_emails)} detail="Importance 70 or more" icon={Zap} tone="amber" />
        <StatCard to="/emails?requires_action=true&sort=urgency" label="Needs action" value={number(stats.emails_requiring_action)} detail="Most urgent first" icon={CircleAlert} tone="rose" />
        <StatCard to="/documents" label="Documents" value={number(stats.document_emails)} detail="With attachments" icon={FileCheck2} tone="green" />
      </section>

      <div className="dashboard-columns">
        <section className="panel">
          <div className="panel-heading"><div><h2>Needs your attention</h2><p>Emails that ask you to do something</p></div>{stats.emails_requiring_action > 0 && <Link className="subtle-link" to="/emails?requires_action=true&sort=urgency">View all <ArrowUpRight size={14} /></Link>}</div>
          {stats.emails_requiring_action > 0 ? (
            <Link className="attention-summary" to="/emails?requires_action=true&sort=urgency">
              <span className="attention-number">{number(stats.emails_requiring_action)}</span>
              <span><strong>{stats.emails_requiring_action === 1 ? 'email needs' : 'emails need'} an action or reply</strong><small>Sorted by urgency, so the most pressing come first.</small></span>
              <ArrowRight size={16} />
            </Link>
          ) : (
            <div className="panel-empty"><strong>{hasArchive ? 'You’re all caught up' : 'Nothing here yet'}</strong><span>{hasArchive ? 'Emails that need an action or a reply will appear here.' : 'Import and analyze your emails to see what needs you.'}</span></div>
          )}
        </section>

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

        <section className="panel">
          <div className="panel-heading"><div><h2>Cleanup</h2><p>Old promotions you could archive</p></div><Link className="subtle-link" to="/cleanup">Open <ArrowUpRight size={14} /></Link></div>
          {stats.cleanup_proposals ? (
            <Link className="attention-summary" to="/cleanup"><span className="attention-number attention-number-neutral">{number(stats.cleanup_proposals)}</span><span><strong>{stats.cleanup_proposals === 1 ? 'group is' : 'groups are'} ready for review</strong><small>Nothing changes in Gmail until you approve.</small></span><ArrowRight size={16} /></Link>
          ) : (
            <div className="panel-empty"><strong>No suggestions right now</strong><span>Run a scan in Cleanup to find old, read promotions.</span></div>
          )}
        </section>

        <section className="panel">
          <div className="panel-heading"><div><h2>Analysis</h2><p>How much of your archive the AI has read</p></div><Link className="subtle-link" to="/settings">Settings <ArrowUpRight size={14} /></Link></div>
          <div className="coverage">
            <div className="coverage-figure"><b>{stats.classification_coverage}%</b><span>analyzed</span></div>
            <div className="coverage-track" role="progressbar" aria-label="Analysis coverage" aria-valuemin={0} aria-valuemax={100} aria-valuenow={stats.classification_coverage}><span style={{ width: `${Math.min(100, stats.classification_coverage)}%` }} /></div>
            <div className="coverage-details"><span>{number(analyzed)} analyzed</span><span>{number(stats.unclassified_emails)} waiting</span></div>
          </div>
        </section>
      </div>
      {!hasArchive && <p className="dashboard-bottom-note"><ShieldCheck size={13} /> Your emails stay on this device. Only the text of emails you analyze is sent to Gemini.</p>}
    </div>
  )
}
