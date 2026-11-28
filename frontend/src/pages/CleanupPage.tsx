import { Button } from '@material-tailwind/react'
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import { AlertCircle, Archive, CheckCircle2, Clock3, History, LoaderCircle, RefreshCw, ShieldAlert, ShieldCheck, X } from 'lucide-react'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import type { CleanupProposal } from '../types/dashboard'

function dateLabel(value: string | null) {
  if (!value) return 'Date unavailable'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

export function CleanupPage() {
  const { demoMode } = useOutletContext<AppOutletContext>()
  const [confirming, setConfirming] = useState<CleanupProposal | null>(null)
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const settings = useQuery({ queryKey: ['settings'], queryFn: ({ signal }) => api.settingsStatus(signal), enabled: !demoMode })
  const proposals = useQuery({ queryKey: ['cleanup-proposals'], queryFn: ({ signal }) => api.cleanupProposals(signal), enabled: !demoMode })
  const history = useQuery({ queryKey: ['cleanup-history'], queryFn: ({ signal }) => api.cleanupHistory(signal), enabled: !demoMode })
  const refresh = () => Promise.all([
    queryClient.invalidateQueries({ queryKey: ['cleanup-proposals'] }),
    queryClient.invalidateQueries({ queryKey: ['cleanup-history'] }),
    queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
  ])
  const scan = useMutation({ mutationFn: api.scanCleanup, onSuccess: refresh })
  const dismiss = useMutation({ mutationFn: api.dismissCleanup, onSuccess: refresh })
  const archive = useMutation({ mutationFn: api.archiveCleanup, onSuccess: refresh, onSettled: () => setConfirming(null) })
  const archiveEnabled = settings.data?.gmail_modifications_enabled === true

  return (
    <div className="email-explorer cleanup-page">
      <div className="email-explorer-heading">
        <div><span className="eyebrow"><span className="eyebrow-mark" /> REVIEW BEFORE ACTION</span><h1>Cleanup Center</h1><p>Recommendations are generated from the local archive. Gmail stays unchanged until you approve an archive group.</p></div>
        <Button className="button button-primary" onClick={() => scan.mutate()} disabled={demoMode || scan.isPending}><RefreshCw className={scan.isPending ? 'spin' : ''} size={15} />{scan.isPending ? 'Scanning…' : 'Scan for recommendations'}</Button>
      </div>
      {!demoMode && <div className="cleanup-safety-banner"><ShieldCheck size={17} /><span><b>Protected by default.</b> Only classified, read Promotions messages older than 30 days are suggested. High importance and personal, professional, financial, legal, government, insurance, health, and travel categories are excluded. Suggestions use your last sync; sync first for fresh labels and read state. Nothing is permanently deleted.</span></div>}
      {scan.isError && <div className="inline-error" role="alert">{scan.error.message}</div>}
      {dismiss.isError && <div className="inline-error" role="alert">{dismiss.error.message}</div>}
      {archive.isError && <div className="inline-error" role="alert">{archive.error.message}</div>}
      {scan.data && <div className="cleanup-action-message" role="status"><CheckCircle2 size={15} />{scan.data.message}</div>}
      {dismiss.data && <div className="cleanup-action-message" role="status"><CheckCircle2 size={15} />{dismiss.data.message}</div>}
      {archive.data && <div className={`cleanup-action-message ${archive.data.status === 'awaiting_review' ? 'cleanup-action-warning' : ''}`} role="status">{archive.data.status === 'awaiting_review' ? <ShieldAlert size={15} /> : <CheckCircle2 size={15} />}{archive.data.message}</div>}
      {demoMode ? <div className="email-explorer-empty"><ShieldAlert size={24} /><b>Cleanup is disabled in demo mode</b><span>Connect a local archive before reviewing live recommendations.</span></div>
        : proposals.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading recommendations…</div>
          : proposals.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load recommendations</b><span>{proposals.error.message}</span></div>
            : proposals.data.items.length === 0 ? <div className="email-explorer-empty"><CheckCircle2 size={24} /><b>No pending cleanup recommendations</b><span>Run a scan to look for older read Promotions messages that may be ready to archive.</span></div>
              : <section className="cleanup-proposal-list" aria-label="Cleanup recommendations">
                {proposals.data.items.map((proposal) => <article className="cleanup-proposal-card" key={proposal.id}>
                  <div className="cleanup-proposal-head"><span className="cleanup-proposal-icon"><Archive size={17} /></span><div><h2>{proposal.group_name}</h2><p>{proposal.email_count.toLocaleString()} messages · Archive recommendation</p></div>{proposal.confidence !== null && <span className="cleanup-confidence">{Math.round(proposal.confidence * 100)}% match</span>}</div>
                  <p className="cleanup-proposal-reason">{proposal.reason}</p>
                  <div className="cleanup-samples">{proposal.samples.map((sample) => <Button key={sample.id} onClick={() => navigate(`/emails?sender=${encodeURIComponent(proposal.sender_email || sample.sender_email)}&open=${sample.id}`)}><span>{sample.subject}</span><small>{dateLabel(sample.received_at)}</small></Button>)}</div>
                  <div className="cleanup-proposal-footer"><Link to={`/emails?sender=${encodeURIComponent(proposal.sender_email || '')}`}>View all messages from this sender</Link><div><Button className="button button-secondary" onClick={() => dismiss.mutate(proposal.id)} disabled={dismiss.isPending || archive.isPending}><X size={14} /> Dismiss</Button><Button className="button button-primary" onClick={() => setConfirming(proposal)} disabled={!archiveEnabled || archive.isPending}><Archive size={14} /> Archive group</Button></div></div>
                  {!archiveEnabled && <p className="cleanup-disabled-hint">Gmail changes are off. Set <code>ENABLE_GMAIL_MODIFICATIONS=true</code> in the backend environment, then <Link to="/settings">reconnect Gmail</Link> to grant archive access.</p>}
                </article>)}
              </section>}
      {!demoMode && <section className="cleanup-history-panel"><div className="cleanup-history-heading"><div><History size={16} /><h2>Recent decisions</h2></div><span>Audit history</span></div>
        {history.isPending ? <span className="cleanup-history-empty"><Clock3 size={14} /> Loading history…</span> : history.isError ? <span className="cleanup-history-empty">{history.error.message}</span> : history.data.items.length === 0 ? <span className="cleanup-history-empty"><Clock3 size={14} /> Reviewed actions will appear here.</span> : history.data.items.slice(0, 8).map((entry) => <div className="cleanup-history-row" key={entry.id}><span className={`cleanup-history-status cleanup-status-${entry.result}`}>{entry.result}</span><b>{entry.action === 'archive' ? entry.result === 'completed' ? 'Archived message' : entry.result === 'skipped' ? 'Skipped after safety check' : 'Archive attempt failed' : 'Dismissed recommendation'}</b><time>{dateLabel(entry.created_at)}</time></div>)}
      </section>}
      {confirming && <div className="email-detail-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !archive.isPending) setConfirming(null) }}><section className="cleanup-confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="cleanup-confirm-title"><Button className="icon-button cleanup-confirm-close" onClick={() => setConfirming(null)} aria-label="Close confirmation" disabled={archive.isPending}><X size={17} /></Button><span className="cleanup-confirm-icon"><Archive size={21} /></span><h2 id="cleanup-confirm-title">Archive {confirming.email_count} messages?</h2><p>This removes the Inbox label from the selected read Promotions messages. You can still find them in Gmail's All Mail. No message will be permanently deleted.</p><div className="cleanup-confirm-actions"><Button className="button button-secondary" onClick={() => setConfirming(null)} disabled={archive.isPending}>Cancel</Button><Button className="button button-primary" onClick={() => archive.mutate(confirming.id)} disabled={archive.isPending}><Archive size={14} />{archive.isPending ? 'Archiving…' : 'Confirm archive'}</Button></div></section></div>}
    </div>
  )
}
