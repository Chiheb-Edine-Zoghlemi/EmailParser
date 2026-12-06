import { Button, Input } from '@material-tailwind/react'
import { Link, useOutletContext } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { AlertTriangle, Check, CircleHelp, Database, KeyRound, Mail, Pause, Play, Plus, RefreshCw, ShieldCheck, Sparkles, Trash2, Wrench } from 'lucide-react'
import { JobProgress } from '../components/ui/JobProgress'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'

const IMPORT_JOBS = ['gmail_sync', 'gmail_sync_continue', 'gmail_full_sync']
const ACTIVE = ['queued', 'running']

function dateTime(value: string | null | undefined) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : 'Never'
}

export function SettingsPage() {
  const { demoMode, data, gmailStatus, connectGmail, syncGmail, accounts } = useOutletContext<AppOutletContext>()
  const queryClient = useQueryClient()
  // Poll only while a job runs; the shell refreshes it once more when the job ends.
  const settings = useQuery({ queryKey: ['settings-status'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode, refetchInterval: () => (ACTIVE.includes(data?.latest_job?.status ?? '') ? 2000 : false) })
  const [aiBatchDraft, setAiBatchDraft] = useState('5')
  const [batchSaved, setBatchSaved] = useState(false)

  // Only one background job runs at a time; the latest one tells us what is happening.
  const job = data?.latest_job
  const jobRunning = ACTIVE.includes(job?.status ?? '')
  const importJob = job && IMPORT_JOBS.includes(job.job_type) ? job : null
  const analysisJob = job?.job_type === 'ai_classification' ? job : null
  const connecting = job?.job_type === 'gmail_oauth' && jobRunning
  const importing = !!importJob && ACTIVE.includes(importJob.status)
  const analyzing = !!analysisJob && ACTIVE.includes(analysisJob.status)
  const otherJobRunning = jobRunning && !importing && !analyzing
  const importPaused = importJob?.status === 'paused'
  const analysisPaused = analysisJob?.status === 'paused'
  const pendingAnalysis = settings.data?.pending_analysis_emails ?? 0
  const geminiReady = !!settings.data?.gemini_configured && !!settings.data?.gemini_model

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
  }
  const classifyMutation = useMutation({ mutationFn: (fullReprocess: boolean) => api.startClassification(fullReprocess), onSuccess: refresh })
  const pauseMutation = useMutation({ mutationFn: (jobId: number) => api.pauseJob(jobId), onSuccess: refresh })
  // Removing an account changes every page's data, so reload everything.
  // Turning cleanup on opens Google to approve the extra permission for that account.
  const accessMutation = useMutation({
    mutationFn: ({ accountId, allow }: { accountId: number; allow: boolean }) => api.setCleanupAccess(accountId, allow),
    onSuccess: () => { refresh(); void queryClient.invalidateQueries({ queryKey: ['accounts'] }) },
  })
  const removeMutation = useMutation({ mutationFn: (accountId: number) => api.removeAccount(accountId), onSuccess: () => void queryClient.resetQueries() })
  const batchSizeMutation = useMutation({
    mutationFn: (size: number) => api.updateAiBatchSize(size),
    onSuccess: (updated) => {
      queryClient.setQueryData(['settings-status'], updated)
      setAiBatchDraft(String(updated.ai_batch_size))
      setBatchSaved(true)
    },
  })
  useEffect(() => {
    if (settings.data) setAiBatchDraft(String(settings.data.ai_batch_size))
  }, [settings.data?.ai_batch_size])
  const batchSizeNumber = Number(aiBatchDraft)
  const validBatchSize = Number.isInteger(batchSizeNumber) && batchSizeNumber >= 1 && batchSizeNumber <= 20
  const batchSizeChanged = settings.data !== undefined && settings.data.ai_batch_size !== batchSizeNumber
  const pausing = pauseMutation.isPending || job?.message?.startsWith('Pausing') === true

  const busyReason = (other: string) => jobRunning ? `Wait until ${other} finishes or pause it.` : undefined

  return (
    <div className="settings-page">
      <div className="settings-heading">
        <div><h1>Settings</h1><p>Import your Gmail, analyze it with AI, and control both separately.</p></div>
        <div className="local-settings-badge"><span className="local-status-dot" /> Stored locally</div>
      </div>

      {!demoMode && settings.isError && <div className="inline-error" role="alert">Could not load the current settings: {settings.error.message} <button type="button" className="subtle-link" onClick={() => void settings.refetch()}>Try again</button></div>}
      {demoMode && <div className="settings-demo-note"><AlertTriangle size={15} /> Demo mode is showing sample dashboard data. Connections are disabled in demo mode.</div>}

      <section className="settings-section">
        <div className="settings-section-title"><span>01</span><div><h2>Email import</h2><p>Copies emails from your Gmail accounts into this archive. It does not analyze them.</p></div></div>
        <article className="settings-card">
          <div className="settings-card-heading"><div className="settings-card-icon settings-icon-blue"><Mail size={18} /></div><div><h3>Gmail accounts</h3><p>{settings.data?.gmail_modifications_enabled ? 'Read access plus archive actions you approve.' : 'Read-only access.'} Each account keeps its own import progress.</p></div><span className={`status-pill ${accounts.length ? 'status-pill-green' : ''}`}><span />{accounts.length ? `${accounts.length} connected` : 'None connected'}</span></div>
          {!demoMode && !gmailStatus?.credentials_configured && <div className="settings-inline-callout"><CircleHelp size={15} /><span>Place your Google Desktop OAuth client JSON at <code>credentials/credentials.json</code>. The credentials directory is excluded from Git.</span></div>}
          {importing && <JobProgress job={importJob} startingMessage="Starting import…" label="Import progress" completedLabel="imported" />}
          {!importing && importPaused && <div className="settings-paused-note" role="status"><Pause size={14} /> Import is paused. Continue picks up from each account's last saved page.</div>}
          {accounts.length > 0 && <ul className="account-list">
            {accounts.map((account) => (
              <li key={account.id} className="account-row">
                <span className="account-avatar" aria-hidden="true">{account.email.charAt(0).toUpperCase()}</span>
                <div className="account-copy">
                  <b>{account.email}</b>
                  <small>{account.email_count.toLocaleString()} emails · {account.unread_count.toLocaleString()} unread · last complete import {dateTime(account.last_successful_sync_at)}</small>
                  {account.last_error
                    ? <small className="account-error" role="alert">Last import failed{account.last_attempt_at ? ` (${dateTime(account.last_attempt_at)})` : ''}: {account.last_error}</small>
                    : account.last_result && <small className="account-result">Last import: {account.last_result}{account.last_attempt_at ? ` · ${dateTime(account.last_attempt_at)}` : ''}</small>}
                </div>
                <div className="account-actions">
                  {!account.signed_in && <span className="status-pill">Signed out</span>}
                  {(!account.signed_in || /sign-in|reconnect/i.test(account.last_error ?? '')) && <Button className="button button-secondary" onClick={() => connectGmail.mutate()} disabled={demoMode || jobRunning || connectGmail.isPending} title={`Sign in again and choose ${account.email} in Google's account chooser`}>Reconnect</Button>}
                  <label className={`cleanup-switch account-cleanup-switch ${account.allow_modifications && !account.can_modify ? 'account-cleanup-pending' : ''}`} title={account.can_modify ? 'Cleanup actions allowed. Turn off to stop them.' : account.allow_modifications ? 'Sign in again to grant the permission' : 'Allow archive, mark as read, and trash for this account'}>
                    <input type="checkbox" checked={account.can_modify} disabled={demoMode || accessMutation.isPending || (jobRunning && !account.can_modify)} onChange={() => accessMutation.mutate({ accountId: account.id, allow: !account.can_modify })} />
                    <span aria-hidden="true" />
                    <small>{account.can_modify ? 'Cleanup on' : account.allow_modifications ? 'Re-approve' : 'Allow cleanup'}</small>
                  </label>
                  {account.resume_available && <span className="status-pill account-paused">Unfinished</span>}
                  <Button className="button button-secondary" onClick={() => syncGmail.mutate({ accountId: account.id, continueSync: account.resume_available })} disabled={demoMode || jobRunning || syncGmail.isPending || !account.signed_in} title={busyReason('the current job')}>
                    {account.resume_available ? <><Play size={14} /> Continue</> : <><RefreshCw size={14} /> Import</>}
                  </Button>
                  <Button className="button button-secondary" onClick={() => { if (window.confirm(`Rebuild ${account.email} from Gmail? Its local emails no longer in Gmail are removed. Analysis of unchanged emails is kept.`)) syncGmail.mutate({ accountId: account.id, fullResync: true }) }} disabled={demoMode || jobRunning || syncGmail.isPending || !account.signed_in}>Full refresh</Button>
                  <Button className="icon-button account-remove" aria-label={`Remove ${account.email}`} title="Remove account" onClick={() => { if (window.confirm(`Remove ${account.email}? Its ${account.email_count.toLocaleString()} emails and their analysis are deleted from this archive. Nothing changes in Gmail.`)) removeMutation.mutate(account.id) }} disabled={demoMode || jobRunning || removeMutation.isPending}><Trash2 size={16} /></Button>
                </div>
              </li>
            ))}
          </ul>}
          <div className="settings-card-actions">
            {importing ? (
              <Button className="button button-secondary" onClick={() => importJob && pauseMutation.mutate(importJob.id)} disabled={pausing}><Pause size={14} /> {pausing ? 'Pausing after this page…' : 'Pause import'}</Button>
            ) : (
              <>
                {accounts.length > 1 && <Button className="button button-primary" onClick={() => syncGmail.mutate(false)} disabled={demoMode || jobRunning || syncGmail.isPending} title={busyReason('the current job')}><RefreshCw size={14} /> Import all accounts</Button>}
                <Button className={`button ${accounts.length ? 'button-secondary' : 'button-primary'}`} onClick={() => connectGmail.mutate()} disabled={demoMode || !gmailStatus?.credentials_configured || connectGmail.isPending || jobRunning}>
                  <Plus size={14} /> {connecting ? 'Waiting for Google…' : connectGmail.isPending ? 'Starting…' : accounts.length ? 'Add another account' : 'Connect Gmail'}
                </Button>
              </>
            )}
            {connecting && <span className="settings-progress">Finish signing in in your browser. Choose the account to add; this expires after 2 minutes.</span>}
            {analyzing && <span className="settings-progress">Analysis is running. Pause it to import.</span>}
          </div>
          {accessMutation.isError && <div className="inline-error" role="alert">{accessMutation.error.message}</div>}
          {(connectGmail.isError || syncGmail.isError || removeMutation.isError || (importJob?.status === 'failed' && !importing)) && <div className="inline-error" role="alert">{connectGmail.error?.message ?? syncGmail.error?.message ?? removeMutation.error?.message ?? importJob?.message}</div>}
          {!importing && importJob?.status === 'completed' && importJob.message && <div className="settings-done-note" role="status"><Check size={14} /> {importJob.message}</div>}
          {removeMutation.data && <div className="settings-done-note" role="status"><Check size={14} /> Account removed with {removeMutation.data.removed_emails.toLocaleString()} emails.</div>}
          <div className="settings-card-footnote"><ShieldCheck size={14} /><span>Each account signs in separately and uses {settings.data?.gmail_modifications_enabled ? <><code>gmail.readonly</code> and <code>gmail.modify</code></> : <code>gmail.readonly</code>}. Email data is stored in local SQLite.</span></div>
        </article>
      </section>

      <section className="settings-section">
        <div className="settings-section-title"><span>02</span><div><h2>Email analysis</h2><p>Reads imported emails with Gemini: summary, category, keywords, document type, entities, and scores.</p></div></div>
        <article className="settings-card">
          <div className="settings-card-heading"><div className="settings-card-icon settings-icon-neutral"><Sparkles size={18} /></div><div><h3>Gemini analysis</h3><p>New labels are placed into your Knowledge center groups when a run finishes.</p></div><span className={`status-pill ${geminiReady ? 'status-pill-green' : ''}`}><span />{geminiReady ? 'Ready' : 'Not configured'}</span></div>
          <div className="settings-detail-grid">
            <div><span>Model</span><b>{settings.data?.gemini_model ?? 'Not selected'}</b></div>
            <div><span>Waiting for analysis</span><b>{pendingAnalysis.toLocaleString()}</b></div>
            <div><span>Analyzed</span><b>{Math.max(0, (data?.stats.total_emails ?? 0) - (data?.stats.unclassified_emails ?? 0)).toLocaleString()}</b></div>
            <div><span>Emails per request</span><b>{settings.data?.ai_batch_size ?? '—'}</b></div>
          </div>
          <div className="settings-inline-callout"><KeyRound size={15} /><span>Keys stay in the backend. Analysis sends email text, selected headers, and attachment names (not files) to the configured Gemini model.</span></div>
          {analyzing && <JobProgress job={analysisJob} startingMessage="Starting analysis…" label="Analysis progress" completedLabel="analyzed" />}
          {!analyzing && analysisPaused && <div className="settings-paused-note" role="status"><Pause size={14} /> Analysis is paused with {pendingAnalysis.toLocaleString()} emails left. Continue resumes with those.</div>}
          <div className="settings-card-actions">
            {analyzing ? (
              <Button className="button button-secondary" onClick={() => analysisJob && pauseMutation.mutate(analysisJob.id)} disabled={pausing}><Pause size={14} /> {pausing ? 'Pausing after this batch…' : 'Pause analysis'}</Button>
            ) : (
              <>
                <Button className="button button-primary" onClick={() => classifyMutation.mutate(false)} disabled={demoMode || !geminiReady || pendingAnalysis === 0 || classifyMutation.isPending || jobRunning} title={busyReason('the current job')}>
                  <Play size={14} /> {pendingAnalysis === 0 ? 'Everything is analyzed' : analysisPaused ? `Continue analysis (${pendingAnalysis.toLocaleString()} left)` : `Analyze ${pendingAnalysis.toLocaleString()} emails`}
                </Button>
                <Button className="button button-secondary" onClick={() => { if (window.confirm('Analyze every archived email again? This sends their text to Gemini again and adds to each email’s analysis history. Gmail is not changed. You can pause it at any time.')) classifyMutation.mutate(true) }} disabled={demoMode || !geminiReady || (data?.stats.total_emails ?? 0) === 0 || classifyMutation.isPending || jobRunning}>Reanalyze all</Button>
              </>
            )}
            {importing && <span className="settings-progress">Import is running. Pause it to analyze.</span>}
            {otherJobRunning && !connecting && <span className="settings-progress">{job?.message ?? 'Another task is running.'}</span>}
          </div>
          {!demoMode && <div className="ai-batch-settings">
            <label htmlFor="ai-batch-size"><span>Emails per AI request</span><Input id="ai-batch-size" type="number" min={1} max={20} step={1} value={aiBatchDraft} onChange={(event) => { setAiBatchDraft(event.target.value); setBatchSaved(false) }} color="primary" /></label>
            <Button className="button button-secondary" onClick={() => validBatchSize && batchSizeMutation.mutate(batchSizeNumber)} disabled={!settings.data || !validBatchSize || !batchSizeChanged || batchSizeMutation.isPending || analyzing}>{batchSizeMutation.isPending ? 'Saving…' : 'Save batch size'}</Button>
            <small>Recommended: 5 emails per request. Larger batches mean fewer requests but more tokens at once.</small>
            {batchSaved && <small className="ai-batch-saved" role="status">Saved. The next analysis run uses this size.</small>}
            {batchSizeMutation.isError && <small className="inline-error" role="alert">{batchSizeMutation.error.message}</small>}
          </div>}
          {!geminiReady && !demoMode && <div className="settings-inline-callout"><CircleHelp size={15} /><span>Set <code>GEMINI_API_KEY</code> and <code>GEMINI_MODEL</code> in the backend environment to enable analysis.</span></div>}
          {(classifyMutation.isError || pauseMutation.isError || (analysisJob?.status === 'failed' && !analyzing)) && <div className="inline-error" role="alert">{classifyMutation.error?.message ?? pauseMutation.error?.message ?? analysisJob?.message}</div>}
          {!analyzing && analysisJob?.status === 'completed' && analysisJob.failed_items > 0 && <div className="inline-error" role="alert">Analysis finished with {analysisJob.failed_items.toLocaleString()} emails to retry. Start analysis again to retry them.</div>}
        </article>
      </section>

      <div className="settings-grid">
        <section className="settings-section">
          <div className="settings-section-title"><span>03</span><div><h2>Safety & cleanup</h2><p>Gmail changes require explicit approval</p></div></div>
          <article className="settings-card compact-settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon settings-icon-amber"><ShieldCheck size={18} /></div><div><h3>Cleanup actions</h3><p>Archive, mark as read, and move to trash from the Cleanup page.</p></div></div>
            <div className="settings-protection"><span className={`protection-switch ${accounts.some((account) => account.can_modify) ? 'protection-switch-on' : ''}`}><span /></span><div><b>{accounts.filter((account) => account.can_modify).length} of {accounts.length} accounts allowed</b><small>Turn it on per account above. Google asks you to approve the extra permission.</small></div></div>
            <div className="settings-inline-callout"><AlertTriangle size={15} /><span>Every action needs your approval (or a rule you created), is checked against the protection rules again right before it runs, and can be undone for 30 days. MailPilot never deletes messages for good.</span></div>
            <div className="settings-card-footnote"><Wrench size={14} /><span><Link to="/cleanup">Open Cleanup</Link> to review suggestions and rules.</span></div>
          </article>
        </section>

        <section className="settings-section database-section">
          <div className="settings-section-title"><span>04</span><div><h2>Database</h2><p>Local storage and schema</p></div></div>
          <article className="settings-card compact-settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon settings-icon-green"><Database size={18} /></div><div><h3>Local SQLite archive</h3><p>Database file path and migration status</p></div></div>
            <div className="settings-detail-grid settings-detail-single"><div><span>Database location</span><b><code>data/mailpilot.db</code></b></div><div><span>Emails per import page</span><b>{settings.data?.email_batch_size ?? '—'}</b></div></div>
            <div className="settings-card-footnote"><ShieldCheck size={14} /><span>Database files and OAuth tokens are excluded from Git.</span></div>
          </article>
        </section>
      </div>
    </div>
  )
}
