import { Button, Input } from '@material-tailwind/react'
import { useOutletContext } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Activity, AlertTriangle, Check, CircleHelp, Database, KeyRound, Mail, RefreshCw, ShieldCheck, Sparkles, Wrench } from 'lucide-react'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'

function dateTime(value: string | null | undefined) {
  return value ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : 'Never'
}

export function SettingsPage() {
  const { demoMode, data, gmailStatus, connectGmail, syncGmail } = useOutletContext<AppOutletContext>()
  const queryClient = useQueryClient()
  const settings = useQuery({ queryKey: ['settings-status'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode, refetchInterval: 2000 })
  const [aiBatchDraft, setAiBatchDraft] = useState('5')
  const [batchSaved, setBatchSaved] = useState(false)
  const activeJob = data?.latest_job
  const jobRunning = ['queued', 'running'].includes(activeJob?.status ?? '')
  const busy = jobRunning && ['gmail_sync', 'gmail_sync_continue', 'gmail_full_sync', 'gmail_oauth'].includes(activeJob?.job_type ?? '')
  // Email analysis only; organizing labels shows its own progress in the Knowledge center.
  const isAiJob = activeJob?.job_type === 'ai_classification'
  const aiBusy = isAiJob && jobRunning
  const syncCanContinue = settings.data?.sync_resume_available === true
  const pendingAnalysis = settings.data?.pending_analysis_emails ?? 0
  const analysisRunning = aiBusy || (busy && activeJob?.message?.toLowerCase().includes('analyz') === true)
  const aiProgressJob = isAiJob ? activeJob : null
  const analysisTotal = aiProgressJob?.total_items ?? 0
  const analysisProcessed = (aiProgressJob?.completed_items ?? 0) + (aiProgressJob?.failed_items ?? 0)
  const analysisPercent = analysisTotal > 0 ? Math.min(100, Math.round((analysisProcessed / analysisTotal) * 100)) : 0
  const classifyMutation = useMutation({
    mutationFn: (fullReprocess: boolean) => api.startClassification(fullReprocess),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
    },
  })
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

  return (
    <div className="settings-page">
      <div className="settings-heading">
        <div><span className="eyebrow"><span className="eyebrow-mark" /> PREFERENCES & CONNECTIONS</span><h1>Settings</h1><p>Manage local connections and see which controls are active.</p></div>
        <div className="local-settings-badge"><span className="local-status-dot" /> Stored locally</div>
      </div>

      {demoMode && <div className="settings-demo-note"><AlertTriangle size={15} /> Demo mode is showing sample dashboard data. Connections are disabled in demo mode.</div>}

      <section className="settings-section">
        <div className="settings-section-title"><span>01</span><div><h2>Gmail</h2><p>Incremental sync, full refresh, and saved progress</p></div></div>
        <article className="settings-card gmail-settings-card">
          <div className="settings-card-heading"><div className="settings-card-icon settings-icon-blue"><Mail size={18} /></div><div><h3>Gmail connection</h3><p>{settings.data?.gmail_modifications_enabled ? 'Read access plus explicitly approved archive actions.' : 'Read-only access and local synchronization.'}</p></div><span className={`status-pill ${gmailStatus?.connected ? 'status-pill-green' : ''}`}><span />{gmailStatus?.connected ? 'Connected' : 'Not connected'}</span></div>
          <div className="settings-detail-grid">
            <div><span>Google account</span><b>{gmailStatus?.account_email ?? 'No account connected'}</b></div>
            <div><span>OAuth client file</span><b>{gmailStatus?.credentials_configured ? 'Configured' : 'Missing'}</b></div>
            <div><span>Last successful sync</span><b>{dateTime(gmailStatus?.last_successful_sync_at)}</b></div>
            <div><span>Sync status</span><b>{gmailStatus?.status ?? 'Unavailable in demo'}</b></div>
          </div>
          {!demoMode && !gmailStatus?.credentials_configured && <div className="settings-inline-callout"><CircleHelp size={15} /><span>Place your Google Desktop OAuth client JSON at <code>credentials/credentials.json</code>. The credentials directory is excluded from Git.</span></div>}
          <div className="settings-card-actions">
            {!gmailStatus?.connected ? (
              <Button className="button button-primary" onClick={() => connectGmail.mutate()} disabled={demoMode || !gmailStatus?.credentials_configured || connectGmail.isPending || jobRunning}>
                {busy && activeJob?.job_type === 'gmail_oauth' ? 'Waiting for Google...' : connectGmail.isPending ? 'Starting…' : 'Connect Gmail'}
              </Button>
            ) : (
              <>
                <Button className="button button-primary" onClick={() => syncGmail.mutate(false)} disabled={demoMode || syncGmail.isPending || jobRunning}>
                  <RefreshCw size={14} /> {busy ? 'Sync in progress…' : 'Sync now'}
                </Button>
                {syncCanContinue && <Button className="button button-secondary" onClick={() => syncGmail.mutate({ continueSync: true })} disabled={demoMode || syncGmail.isPending || jobRunning}><RefreshCw size={14} /> Continue sync</Button>}
                <Button className="button button-secondary" onClick={() => { if (window.confirm('Rebuild the local archive from the current Gmail mailbox? Existing local records absent from Gmail will be removed.')) syncGmail.mutate(true) }} disabled={demoMode || syncGmail.isPending || jobRunning}>
                  Full refresh
                </Button>
                {settings.data?.gmail_modifications_enabled && <Button className="button button-secondary" onClick={() => connectGmail.mutate()} disabled={demoMode || connectGmail.isPending || jobRunning}>{connectGmail.isPending ? 'Opening Google…' : 'Reconnect for archive access'}</Button>}
              </>
            )}
            {busy && activeJob?.job_type === 'gmail_oauth' && <span className="settings-progress">Waiting for the browser callback. If you closed the tab without approving, this sign-in expires after 2 minutes.</span>}
            {jobRunning && activeJob?.job_type !== 'gmail_oauth' && <span className="settings-progress">{activeJob?.message} · {activeJob?.completed_items.toLocaleString()} of {activeJob?.total_items.toLocaleString()} processed</span>}
          </div>
          {(connectGmail.isError || syncGmail.isError || activeJob?.status === 'failed') && <div className="inline-error" role="alert">{connectGmail.error?.message ?? syncGmail.error?.message ?? activeJob?.message}</div>}
          <div className="settings-card-footnote"><ShieldCheck size={14} /><span>OAuth uses {settings.data?.gmail_modifications_enabled ? <><code>gmail.readonly</code> and <code>gmail.modify</code></> : <code>gmail.readonly</code>}. Email data is stored in local SQLite.</span><Check size={14} /></div>
        </article>
      </section>

      <div className="settings-grid">
        <section className="settings-section">
          <div className="settings-section-title"><span>02</span><div><h2>AI intelligence</h2><p>Configuration status</p></div></div>
          <article className="settings-card compact-settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon settings-icon-violet"><Sparkles size={18} /></div><div><h3>Gemini</h3><p>Validated email extraction and knowledge resolution.</p></div></div>
            <div className="settings-detail-grid settings-detail-single"><div><span>API key</span><b>{settings.data?.gemini_configured ? 'Configured locally' : 'Not configured'}</b></div><div><span>Model</span><b>{settings.data?.gemini_model ?? 'Not selected'}</b></div></div>
            <div className="settings-inline-callout"><KeyRound size={15} /><span>Keys stay in the backend. Starting analysis sends email text, selected headers, and attachment metadata (not files) to the configured Gemini model.</span></div>
            <div className="settings-card-actions">
              <Button className="button button-primary" onClick={() => classifyMutation.mutate(false)} disabled={demoMode || !settings.data?.gemini_configured || !settings.data?.gemini_model || pendingAnalysis === 0 || classifyMutation.isPending || jobRunning}>
                {analysisRunning ? 'Analysis in progress…' : classifyMutation.isPending ? 'Starting…' : pendingAnalysis > 0 ? `Continue analysis (${pendingAnalysis.toLocaleString()} pending)` : 'Analysis up to date'}
              </Button>
              <Button className="button button-secondary" onClick={() => { if (window.confirm('Re-run Gemini analysis for all archived emails? This sends their email text for analysis again and adds new classification history. Gmail messages are not changed.')) classifyMutation.mutate(true) }} disabled={demoMode || !settings.data?.gemini_configured || !settings.data?.gemini_model || (data?.stats.total_emails ?? 0) === 0 || classifyMutation.isPending || jobRunning}>Full reanalysis</Button>
              <span className="settings-progress">{pendingAnalysis.toLocaleString()} pending · batch size {settings.data?.ai_batch_size ?? '—'} · auto-create at {Math.round((settings.data?.auto_create_confidence ?? 0.9) * 100)}%</span>
            </div>
            {!demoMode && <div className="ai-batch-settings">
              <label htmlFor="ai-batch-size"><span>Emails per AI request</span><Input id="ai-batch-size" type="number" min={1} max={20} step={1} value={aiBatchDraft} onChange={(event) => { setAiBatchDraft(event.target.value); setBatchSaved(false) }} color="primary" /></label>
              <Button className="button button-secondary" onClick={() => validBatchSize && batchSizeMutation.mutate(batchSizeNumber)} disabled={!settings.data || !validBatchSize || !batchSizeChanged || batchSizeMutation.isPending || jobRunning}>{batchSizeMutation.isPending ? 'Saving…' : 'Save batch size'}</Button>
              <small>Recommended: 5 emails per request. Larger batches reduce request count but use more tokens at once.</small>
              {batchSaved && <small className="ai-batch-saved" role="status">Saved. New analysis and resync jobs will use this size.</small>}
              {batchSizeMutation.isError && <small className="inline-error" role="alert">{batchSizeMutation.error.message}</small>}
            </div>}
            {(classifyMutation.isPending || aiBusy) && <div className="analysis-progress" role="status" aria-live="polite">
              <div className="analysis-progress-heading">
                <div><Activity size={14} /><span>{aiProgressJob?.message ?? 'Starting email analysis…'}</span></div>
                <b>{analysisPercent}%</b>
              </div>
              <div className="analysis-progress-track" role="progressbar" aria-label="Email analysis progress" aria-valuemin={0} aria-valuemax={Math.max(analysisTotal, 1)} aria-valuenow={Math.min(analysisProcessed, analysisTotal)}>
                <span style={{ width: `${analysisPercent}%` }} />
              </div>
              <div className="analysis-progress-counts">
                <span>{analysisProcessed.toLocaleString()} of {analysisTotal.toLocaleString()} processed</span>
                <span>{(aiProgressJob?.completed_items ?? 0).toLocaleString()} analyzed · {(aiProgressJob?.failed_items ?? 0).toLocaleString()} need retry</span>
              </div>
            </div>}
            {!settings.data?.gemini_configured && <div className="settings-inline-callout"><CircleHelp size={15} /><span>Set <code>GEMINI_API_KEY</code> and <code>GEMINI_MODEL</code> in the backend environment to enable analysis.</span></div>}
            {(classifyMutation.isError || aiProgressJob?.status === 'failed') && <div className="inline-error" role="alert">{classifyMutation.error?.message ?? aiProgressJob?.message}</div>}
            {!classifyMutation.isPending && aiProgressJob?.status === 'completed' && aiProgressJob.failed_items > 0 && <div className="inline-error" role="alert">AI processing finished with {aiProgressJob.failed_items.toLocaleString()} emails to retry. {aiProgressJob.message}</div>}
            <div className="settings-card-footnote"><Activity size={14} /><span>Confidence controls: review below {Math.round((settings.data?.review_confidence ?? 0.65) * 100)}% · new main categories always need approval</span></div>
          </article>
        </section>

        <section className="settings-section">
          <div className="settings-section-title"><span>03</span><div><h2>Safety & cleanup</h2><p>Gmail changes require explicit approval</p></div></div>
          <article className="settings-card compact-settings-card">
            <div className="settings-card-heading"><div className="settings-card-icon settings-icon-amber"><ShieldCheck size={18} /></div><div><h3>Gmail modifications</h3><p>Archive, trash, labels, and read-state actions.</p></div></div>
            <div className="settings-protection"><span className={`protection-switch ${settings.data?.gmail_modifications_enabled ? 'protection-switch-on' : ''}`}><span /></span><div><b>{settings.data?.gmail_modifications_enabled ? 'Enabled with confirmation' : 'Disabled'}</b><small>Each archive group still requires your approval.</small></div></div>
            <div className="settings-inline-callout"><AlertTriangle size={15} /><span>To enable approved archiving, set <code>ENABLE_GMAIL_MODIFICATIONS=true</code> in the backend environment, restart, then reconnect Gmail to grant the archive scope. MailPilot never permanently deletes messages.</span></div>
            <div className="settings-card-footnote"><Wrench size={14} /><span>Configured flag: {settings.data?.gmail_modifications_enabled ? 'enabled' : 'disabled'}</span></div>
          </article>
        </section>
      </div>

      <section className="settings-section database-section">
        <div className="settings-section-title"><span>04</span><div><h2>Database</h2><p>Local storage and schema</p></div></div>
        <article className="settings-card database-settings-card">
          <div className="settings-card-heading"><div className="settings-card-icon settings-icon-green"><Database size={18} /></div><div><h3>Local SQLite archive</h3><p>Database file path and migration status</p></div></div>
          <div className="settings-detail-grid"><div><span>Database location</span><b><code>data/mailpilot.db</code></b></div><div><span>Email batch size</span><b>{settings.data?.email_batch_size ?? '—'}</b></div><div><span>Database health</span><b>Checked by the API</b></div></div>
          <div className="settings-card-footnote"><ShieldCheck size={14} /><span>Database files and OAuth tokens are excluded from Git.</span></div>
        </article>
      </section>
    </div>
  )
}
