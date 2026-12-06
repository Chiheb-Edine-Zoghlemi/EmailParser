import { useEffect, useMemo, useState, type KeyboardEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext, useSearchParams } from 'react-router-dom'
import { Button } from '@material-tailwind/react'
import { AlertCircle, Archive, BellOff, CheckCircle2, ChevronDown, Clock3, EyeOff, History, LoaderCircle, MailCheck, MailX, MoreHorizontal, RefreshCw, Repeat, RotateCcw, ShieldCheck, Trash2, Undo2, X } from 'lucide-react'
import { api } from '../services/api'
import type { AppOutletContext } from '../types/appContext'
import { LoadError } from '../components/ui/LoadError'
import type { CleanupAction, CleanupProposal } from '../types/dashboard'

const TABS = ['suggestions', 'rules', 'history', 'hidden'] as const
type Tab = typeof TABS[number]
const TAB_LABELS: Record<Tab, string> = { suggestions: 'Suggestions', rules: 'Rules', history: 'History', hidden: 'Hidden' }
const ACTION_LABELS: Record<string, string> = { archive: 'Archived', mark_read: 'Marked as read', trash: 'Moved to trash', unsubscribe: 'Unsubscribed' }
const RULE_ACTIONS: { value: CleanupAction; label: string }[] = [
  { value: 'archive', label: 'Archive' },
  { value: 'mark_read', label: 'Mark as read' },
  { value: 'trash', label: 'Move to trash' },
]

interface Notice {
  text: string
  batchId?: string | null
  link?: string
  tone?: 'ok' | 'warn'
}

function dateLabel(value: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(date)
}

function plural(count: number, one: string, many = `${one}s`) {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`
}

function GroupReview({ proposal, onApply, busy }: { proposal: CleanupProposal; onApply: (action: CleanupAction, emailIds: number[]) => void; busy: boolean }) {
  const emails = useQuery({ queryKey: ['cleanup-emails', proposal.id], queryFn: ({ signal }) => api.cleanupEmails(proposal.id, signal) })
  const [unchecked, setUnchecked] = useState<Set<number>>(new Set())
  const items = emails.data ?? []
  const chosen = items.filter((email) => !unchecked.has(email.id)).map((email) => email.id)
  function toggle(id: number) {
    setUnchecked((old) => { const next = new Set(old); if (next.has(id)) next.delete(id); else next.add(id); return next })
  }
  if (emails.isPending) return <div className="cleanup-review-state"><LoaderCircle size={16} className="spin" /> Loading emails…</div>
  if (emails.isError) return <LoadError compact what="these emails" error={emails.error} onRetry={() => void emails.refetch()} />
  return (
    <div className="cleanup-review">
      <div className="cleanup-review-toolbar">
        <label className="cleanup-check"><input type="checkbox" checked={unchecked.size === 0} onChange={() => setUnchecked(unchecked.size === 0 ? new Set(items.map((email) => email.id)) : new Set())} /> {chosen.length.toLocaleString()} of {items.length.toLocaleString()} selected</label>
        <span>Untick the emails you want to keep.</span>
      </div>
      <ul className="cleanup-review-list">
        {items.map((email) => (
          <li key={email.id}>
            <label className="cleanup-check">
              <input type="checkbox" checked={!unchecked.has(email.id)} onChange={() => toggle(email.id)} />
              <span className={`cleanup-review-subject ${email.is_read ? '' : 'cleanup-review-unread'}`}>{email.subject}</span>
              <small>{email.sender_email}</small>
              <time>{dateLabel(email.received_at)}</time>
            </label>
          </li>
        ))}
      </ul>
      <div className="cleanup-review-actions">
        <Button className="button button-primary" onClick={() => onApply('archive', chosen)} disabled={busy || !chosen.length || !proposal.can_modify}><Archive size={14} /> Archive {chosen.length.toLocaleString()}</Button>
        <Button className="button button-secondary" onClick={() => onApply('mark_read', chosen)} disabled={busy || !chosen.length || !proposal.can_modify}><MailCheck size={14} /> Mark as read</Button>
        <Button className="button button-secondary" onClick={() => onApply('trash', chosen)} disabled={busy || !chosen.length || !proposal.can_modify}><Trash2 size={14} /> Move to trash</Button>
      </div>
    </div>
  )
}

export function CleanupPage() {
  const { demoMode } = useOutletContext<AppOutletContext>()
  const queryClient = useQueryClient()
  const [params, setParams] = useSearchParams()
  const tab: Tab = (TABS as readonly string[]).includes(params.get('tab') ?? '') ? params.get('tab') as Tab : 'suggestions'
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [expanded, setExpanded] = useState<number | null>(null)
  const [menu, setMenu] = useState<number | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [error, setError] = useState<string | null>(null)

  const proposals = useQuery({ queryKey: ['cleanup-proposals'], queryFn: ({ signal }) => api.cleanupProposals(signal), enabled: !demoMode })
  const rules = useQuery({ queryKey: ['cleanup-rules'], queryFn: ({ signal }) => api.cleanupRules(signal), enabled: !demoMode })
  const history = useQuery({ queryKey: ['cleanup-history'], queryFn: ({ signal }) => api.cleanupHistory(signal), enabled: !demoMode && tab === 'history' })
  const hidden = useQuery({ queryKey: ['cleanup-hidden'], queryFn: ({ signal }) => api.cleanupDismissed(signal), enabled: !demoMode })

  const items = proposals.data?.items ?? []
  // Every list here is the account chosen in the sidebar.
  const actionsBlocked = useMemo(() => items.some((item) => !item.can_modify), [items])
  // Drop selections for groups that disappeared (acted on, snoozed, rescanned).
  useEffect(() => {
    setSelected((old) => {
      const next = new Set([...old].filter((id) => items.some((item) => item.id === id)))
      return next.size === old.size ? old : next
    })
  }, [proposals.data]) // eslint-disable-line react-hooks/exhaustive-deps

  const refresh = () => {
    for (const key of ['cleanup-proposals', 'cleanup-history', 'cleanup-rules', 'cleanup-hidden', 'cleanup-emails', 'dashboard', 'emails', 'email']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }
  const run = useMutation({
    mutationFn: async (task: () => Promise<Notice>) => task(),
    onMutate: () => { setError(null); setMenu(null) },
    onSuccess: (result) => { setNotice(result); refresh() },
    onError: (failure: Error) => { setError(failure.message); refresh() },
  })
  const scan = useMutation({ mutationFn: api.scanCleanup, onSuccess: (result) => { setNotice({ text: result.message }); refresh() }, onError: (failure: Error) => setError(failure.message) })

  function apply(proposal: CleanupProposal, action: CleanupAction, emailIds?: number[]) {
    const count = emailIds?.length ?? proposal.email_count
    if (action === 'trash' && !window.confirm(`Move ${plural(count, 'email')} from ${proposal.group_name} to the trash? Gmail keeps trash for 30 days, and you can undo this here.`)) return
    run.mutate(async () => {
      const result = await api.applyCleanup(proposal.id, action, emailIds)
      setExpanded(null)
      return { text: `${result.message}${result.status === 'completed' ? '' : ' The rest of the group is still listed.'}`, batchId: result.batch_id, tone: result.failed ? 'warn' : 'ok' }
    })
  }

  function applySelected(action: CleanupAction) {
    const groups = items.filter((item) => selected.has(item.id) && item.can_modify)
    const total = groups.reduce((sum, item) => sum + item.email_count, 0)
    const verb = action === 'archive' ? 'Archive' : action === 'mark_read' ? 'Mark as read' : 'Move to trash'
    if (!window.confirm(`${verb}: ${plural(total, 'email')} in ${plural(groups.length, 'group')}? You can undo each group from the History tab for 30 days.`)) return
    run.mutate(async () => {
      let done = 0
      let failed = 0
      const errors: string[] = []
      for (const group of groups) {
        try {
          const result = await api.applyCleanup(group.id, action)
          done += result.succeeded
          failed += result.failed
        } catch (failure) {
          // Keep going: one group failing must not hide what the others did.
          errors.push(`${group.group_name}: ${failure instanceof Error ? failure.message : 'failed'}`)
        }
      }
      setSelected(new Set())
      const problems = [failed ? `${plural(failed, 'email')} failed` : '', errors.length ? `${plural(errors.length, 'group')} could not be changed (${errors.join('; ')})` : ''].filter(Boolean).join('; ')
      return {
        text: `${ACTION_LABELS[action]} ${plural(done, 'email')} in ${plural(groups.length - errors.length, 'group')}.${problems ? ` ${problems}.` : ''} Undo any of them from History.`,
        tone: problems ? 'warn' : 'ok',
      }
    })
  }

  function unsubscribe(proposal: CleanupProposal) {
    if (!window.confirm(`Unsubscribe from ${proposal.group_name}? This uses the sender's own unsubscribe link and cannot be undone here.`)) return
    run.mutate(async () => {
      const result = await api.unsubscribe(proposal.id)
      // Browsers block pop-ups opened after a request finishes, so show the link too.
      if (result.method !== 'one_click') window.open(result.url, '_blank', 'noopener,noreferrer')
      return { text: `${result.message} You can also archive the old emails.`, link: result.method === 'one_click' ? undefined : result.url }
    })
  }

  function selectTab(next: Tab) {
    setParams((old) => { const updated = new URLSearchParams(old); if (next === 'suggestions') updated.delete('tab'); else updated.set('tab', next); return updated }, { replace: true })
  }

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = TABS[(index + (event.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length]
    selectTab(next)
    document.getElementById(`cleanup-tab-${next}`)?.focus()
  }

  const counts: Record<Tab, number | undefined> = {
    suggestions: items.length,
    rules: rules.data?.length,
    history: undefined,
    hidden: hidden.data?.items.length,
  }
  const selectedEmails = items.filter((item) => selected.has(item.id)).reduce((sum, item) => sum + item.email_count, 0)
  const busy = run.isPending

  return (
    <div className="email-explorer cleanup-page">
      <div className="email-explorer-heading">
        <div><h1>Cleanup</h1><p>Archive, mark as read, or unsubscribe from old newsletters and promotions. Every action can be undone for 30 days, and nothing is ever deleted for good.</p></div>
        <Button className="button button-primary" onClick={() => scan.mutate()} disabled={demoMode || scan.isPending}><RefreshCw className={scan.isPending ? 'spin' : ''} size={15} />{scan.isPending ? 'Scanning…' : 'Scan now'}</Button>
      </div>

      {notice && <div className={`cleanup-notice ${notice.tone === 'warn' ? 'cleanup-notice-warn' : ''}`} role="status">
        <CheckCircle2 size={16} /><span>{notice.text}{notice.link && <> <a href={notice.link} target="_blank" rel="noopener noreferrer">{notice.link.startsWith('mailto:') ? 'Write the unsubscribe email' : 'Open the unsubscribe page'}</a></>}</span>
        {notice.batchId && <Button className="button button-secondary" onClick={() => run.mutate(async () => { const result = await api.undoCleanup(notice.batchId!); return { text: `Undone: ${plural(result.restored, 'email')} restored in Gmail.` } })} disabled={busy}><Undo2 size={14} /> Undo</Button>}
        <button type="button" className="cleanup-notice-close" aria-label="Dismiss" onClick={() => setNotice(null)}><X size={14} /></button>
      </div>}
      {error && <div className="inline-error" role="alert">{error}</div>}

      <div className="knowledge-tabs" role="tablist" aria-label="Cleanup sections">
        {TABS.map((item, index) => (
          <button key={item} id={`cleanup-tab-${item}`} type="button" role="tab" aria-selected={tab === item} aria-controls="cleanup-tabpanel" tabIndex={tab === item ? 0 : -1} className={`knowledge-tab ${tab === item ? 'knowledge-tab-active' : ''}`} onClick={() => selectTab(item)} onKeyDown={(event) => onTabKeyDown(event, index)}>
            {TAB_LABELS[item]}{counts[item] !== undefined && <span>{counts[item]!.toLocaleString()}</span>}
          </button>
        ))}
      </div>

      <div id="cleanup-tabpanel" role="tabpanel" aria-labelledby={`cleanup-tab-${tab}`}>
        {demoMode ? <div className="email-explorer-empty"><EyeOff size={24} /><b>Cleanup is off in the demo</b><span>It needs your local archive.</span></div> : <>

          {tab === 'suggestions' && <>
            <details className="cleanup-rules-explainer">
              <summary><ShieldCheck size={15} /> What gets suggested, and what is always protected</summary>
              <p>Suggestions are newsletters (emails with an unsubscribe header) and Gmail Promotions in your inbox, older than 30 days, read or not, grouped by who sent them. An email is never suggested when it is starred or marked important in Gmail, has a real attachment, asks for an action or reply, has importance 60 or more, belongs to a category marked Protected in the Knowledge center, or has not been analyzed yet. Each email is checked again just before any action.</p>
            </details>
            {actionsBlocked && <div className="cleanup-permission"><AlertCircle size={16} /><span>Cleanup actions are off for this account. You can still review and unsubscribe. <Link to="/settings">Allow cleanup actions in Settings</Link>.</span></div>}

            {selected.size > 0 && <div className="cleanup-bulk" role="region" aria-label="Selected groups">
              <b>{plural(selected.size, 'group')} selected</b><span>{plural(selectedEmails, 'email')}</span>
              <Button className="button button-primary" onClick={() => applySelected('archive')} disabled={busy}><Archive size={14} /> Archive all</Button>
              <Button className="button button-secondary" onClick={() => applySelected('mark_read')} disabled={busy}><MailCheck size={14} /> Mark all as read</Button>
              <Button className="button button-secondary" onClick={() => applySelected('trash')} disabled={busy}><Trash2 size={14} /> Trash all</Button>
              <button type="button" className="subtle-link" onClick={() => setSelected(new Set())}>Clear selection</button>
            </div>}

            {proposals.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading suggestions…</div>
              : proposals.isError ? <div className="email-explorer-empty email-explorer-error"><AlertCircle size={22} /><b>Could not load suggestions</b><span>{proposals.error.message}</span></div>
                : items.length === 0 ? <div className="email-explorer-empty"><CheckCircle2 size={24} /><b>Nothing to clean up</b><span>Suggestions refresh after every import and analysis. Use Scan now to check right away.</span></div>
                  : <section className="cleanup-proposal-list" aria-label="Cleanup suggestions">
                    {items.length > 1 && <label className="cleanup-check cleanup-select-all"><input type="checkbox" checked={selected.size === items.filter((item) => item.can_modify).length && selected.size > 0} onChange={(event) => setSelected(event.target.checked ? new Set(items.filter((item) => item.can_modify).map((item) => item.id)) : new Set())} /> Select all groups</label>}
                    {items.map((proposal) => (
                      <article className={`cleanup-proposal-card ${selected.has(proposal.id) ? 'cleanup-proposal-selected' : ''}`} key={proposal.id}>
                        <div className="cleanup-proposal-head">
                          <input type="checkbox" className="cleanup-card-check" aria-label={`Select ${proposal.group_name}`} checked={selected.has(proposal.id)} disabled={!proposal.can_modify} onChange={() => setSelected((old) => { const next = new Set(old); if (next.has(proposal.id)) next.delete(proposal.id); else next.add(proposal.id); return next })} />
                          <div>
                            <h2>{proposal.entity_id ? <Link to={`/entities/${proposal.entity_id}`}>{proposal.group_name}</Link> : proposal.group_name}</h2>
                            <p>{proposal.addresses.join(', ')}</p>
                          </div>
                          <span className={`cleanup-kind cleanup-kind-${proposal.kind}`}>{proposal.kind === 'newsletter' ? 'Newsletter' : 'Promotions'}</span>
                        </div>
                        <ul className="cleanup-facts">
                          <li><b>{proposal.email_count.toLocaleString()}</b> old emails{proposal.inbox_share ? ` · ${proposal.inbox_share}% of your inbox` : ''}</li>
                          <li><b>{proposal.unread_count.toLocaleString()}</b> never opened</li>
                          {proposal.recent_total > 0 && <li>You opened <b>{proposal.recent_opened}</b> of the last {proposal.recent_total}</li>}
                        </ul>
                        <div className="cleanup-samples">{proposal.samples.map((sample) => <Link key={sample.id} to={`/emails?sender=${encodeURIComponent(sample.sender_email)}&open=${sample.id}`}><span>{sample.subject}</span><small>{dateLabel(sample.received_at)}</small></Link>)}</div>
                        <div className="cleanup-proposal-footer">
                          <button type="button" className="subtle-link" aria-expanded={expanded === proposal.id} onClick={() => setExpanded(expanded === proposal.id ? null : proposal.id)}><ChevronDown size={14} className={`knowledge-chevron ${expanded === proposal.id ? 'knowledge-chevron-open' : ''}`} /> Review all {proposal.email_count.toLocaleString()} emails</button>
                          <div className="cleanup-actions">
                            <Button className="button button-primary" onClick={() => apply(proposal, 'archive')} disabled={busy || !proposal.can_modify}><Archive size={14} /> Archive all</Button>
                            {proposal.can_unsubscribe && <Button className="button button-secondary" onClick={() => unsubscribe(proposal)} disabled={busy}><MailX size={14} /> Unsubscribe</Button>}
                            <div className="cleanup-menu">
                              <Button className="icon-button" aria-label={`More actions for ${proposal.group_name}`} aria-expanded={menu === proposal.id} onClick={() => setMenu(menu === proposal.id ? null : proposal.id)}><MoreHorizontal size={18} /></Button>
                              {menu === proposal.id && <div className="cleanup-menu-list" role="menu">
                                <button type="button" role="menuitem" onClick={() => apply(proposal, 'mark_read')} disabled={!proposal.can_modify}><MailCheck size={14} /> Mark all as read</button>
                                <button type="button" role="menuitem" onClick={() => apply(proposal, 'trash')} disabled={!proposal.can_modify}><Trash2 size={14} /> Move all to trash</button>
                                <button type="button" role="menuitem" onClick={() => run.mutate(async () => { await api.createCleanupRule(proposal.id, 'archive', 30); return { text: `Rule added: ${proposal.group_name} emails older than 30 days are archived after every import.` } })}><Repeat size={14} /> Always archive after 30 days</button>
                                <button type="button" role="menuitem" onClick={() => run.mutate(async () => ({ text: (await api.snoozeCleanup(proposal.id)).message }))}><Clock3 size={14} /> Snooze for 90 days</button>
                                <button type="button" role="menuitem" onClick={() => run.mutate(async () => ({ text: (await api.neverCleanup(proposal.id)).message }))}><BellOff size={14} /> Never suggest this sender</button>
                              </div>}
                            </div>
                          </div>
                        </div>
                        {expanded === proposal.id && <GroupReview proposal={proposal} busy={busy} onApply={(action, emailIds) => apply(proposal, action, emailIds)} />}
                      </article>
                    ))}
                  </section>}
          </>}

          {tab === 'rules' && (rules.isError ? <LoadError what="rules" error={rules.error} onRetry={() => void rules.refetch()} /> : rules.data?.length ? <ul className="cleanup-rule-list">
            {rules.data.map((rule) => (
              <li key={rule.id} className={rule.enabled ? '' : 'cleanup-rule-off'}>
                <label className="cleanup-switch" title={rule.enabled ? 'Turn off' : 'Turn on'}>
                  <input type="checkbox" checked={rule.enabled} onChange={() => run.mutate(async () => { await api.updateCleanupRule(rule.id, { enabled: !rule.enabled }); return { text: `Rule for ${rule.label} turned ${rule.enabled ? 'off' : 'on'}.` } })} />
                  <span aria-hidden="true" />
                </label>
                <div className="cleanup-rule-copy">
                  <b>{rule.label}</b>
                  <small>{RULE_ACTIONS.find((item) => item.value === rule.action)?.label} emails older than {rule.min_age_days} days, after every import</small>
                  <small>{plural(rule.applied_count, 'email')} handled so far{rule.last_run_at ? ` · last run ${dateLabel(rule.last_run_at)}` : ''}</small>
                </div>
                <select aria-label={`Action for ${rule.label}`} value={rule.action} onChange={(event) => run.mutate(async () => { await api.updateCleanupRule(rule.id, { action: event.target.value as CleanupAction }); return { text: `Rule for ${rule.label} updated.` } })}>
                  {RULE_ACTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                </select>
                <Button className="icon-button" aria-label={`Delete the rule for ${rule.label}`} onClick={() => { if (window.confirm(`Delete the rule for ${rule.label}? Past actions stay in the history.`)) run.mutate(async () => { await api.deleteCleanupRule(rule.id); return { text: 'Rule deleted.' } }) }}><Trash2 size={16} /></Button>
              </li>
            ))}
          </ul> : <div className="email-explorer-empty"><Repeat size={24} /><b>No rules yet</b><span>On a suggestion, open the ⋯ menu and choose “Always archive after 30 days”. Rules run after every import, and their actions can be undone from History.</span></div>)}

          {tab === 'history' && (history.isError ? <LoadError what="history" error={history.error} onRetry={() => void history.refetch()} /> : history.isPending ? <div className="email-explorer-state"><LoaderCircle className="spin" size={20} /> Loading history…</div>
            : (history.data?.items.length ?? 0) === 0 ? <div className="email-explorer-empty"><History size={24} /><b>No actions yet</b><span>Every archive, mark-as-read, trash, and unsubscribe appears here.</span></div>
              : <ul className="cleanup-history-list">
                {history.data!.items.map((batch) => (
                  <li key={batch.batch_id}>
                    <span className={`cleanup-history-action cleanup-history-${batch.action}`}>{ACTION_LABELS[batch.action] ?? batch.action}</span>
                    <div className="cleanup-history-copy">
                      <b>{batch.group_name ?? 'Emails'}{batch.by_rule && <span className="cleanup-account">Rule</span>}</b>
                      <small>{plural(batch.succeeded, 'email')}{batch.failed ? ` · ${batch.failed} failed` : ''} · {dateLabel(batch.created_at)}</small>
                      {batch.subjects.length > 0 && <small className="cleanup-history-subjects">{batch.subjects.join(' · ')}</small>}
                    </div>
                    {batch.undone_at ? <span className="cleanup-account">Undone</span>
                      : batch.can_undo && <Button className="button button-secondary" onClick={() => run.mutate(async () => { const result = await api.undoCleanup(batch.batch_id); return { text: `Undone: ${plural(result.restored, 'email')} restored in Gmail.` } })} disabled={busy}><RotateCcw size={14} /> Undo</Button>}
                  </li>
                ))}
              </ul>)}

          {tab === 'hidden' && (hidden.isError ? <LoadError what="hidden senders" error={hidden.error} onRetry={() => void hidden.refetch()} /> : (hidden.data?.items.length ?? 0) === 0 ? <div className="email-explorer-empty"><EyeOff size={24} /><b>Nothing hidden</b><span>Senders you snooze or never want suggested appear here.</span></div>
            : <ul className="cleanup-history-list">
              {hidden.data!.items.map((item) => (
                <li key={`${item.kind}-${item.id}`}>
                  <span className={`cleanup-history-action ${item.kind === 'never' ? 'cleanup-history-trash' : ''}`}>{item.kind === 'never' ? 'Never' : 'Snoozed'}</span>
                  <div className="cleanup-history-copy"><b>{item.label}</b><small>{item.kind === 'snoozed' ? `Until ${dateLabel(item.until)}` : `Since ${dateLabel(item.created_at)}`}</small></div>
                  <Button className="button button-secondary" onClick={() => run.mutate(async () => ({ text: (await api.restoreCleanup(item.kind, item.id)).message }))} disabled={busy}><RotateCcw size={14} /> Suggest again</Button>
                </li>
              ))}
            </ul>)}
        </>}
      </div>
    </div>
  )
}
