import { Button, Input } from '@material-tailwind/react'
import { useEffect, useRef, useState } from 'react'
import { Menu, Moon, Sun, Monitor, Search, CheckCircle2, X } from 'lucide-react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Sidebar } from './Sidebar'
import { api, setAccountScope, type SyncRequestOptions } from '../../services/api'
import { demoDashboard } from '../../services/demo'
import { useTheme, type ThemeChoice } from '../../context/ThemeProvider'

const demoMode = import.meta.env.VITE_DEMO_MODE === 'true'
const ACCOUNT_KEY = 'mailpilot-account'

function pageName(path: string) {
  const names: Record<string, string> = {
    '/': 'Overview', '/priority': 'Priority inbox', '/emails': 'All emails',
    '/categories': 'Categories', '/keywords': 'Keywords',
    '/entities': 'Entities', '/documents': 'Documents',
    '/cleanup': 'Cleanup', '/knowledge': 'Knowledge center', '/settings': 'Settings',
  }
  if (path.startsWith('/entities/')) return 'Entity'
  return names[path] ?? 'MailPilot'
}

const themeOptions: { value: ThemeChoice; label: string; Icon: typeof Sun }[] = [
  { value: 'light', label: 'Light', Icon: Sun },
  { value: 'dark', label: 'Dark', Icon: Moon },
  { value: 'system', label: 'Match system', Icon: Monitor },
]

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [archiveQuery, setArchiveQuery] = useState('')
  const [toast, setToast] = useState<string | null>(null)
  const pendingGmailJob = useRef<{ jobId: number; kind: 'connect' | 'sync' } | null>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { theme, setTheme } = useTheme()
  // The account chosen in the sidebar applies to every page and is remembered.
  const [accountId, setAccountId] = useState<number | null>(() => {
    let saved: number | null = null
    try { saved = Number(window.localStorage.getItem(ACCOUNT_KEY)) || null } catch { saved = null }
    setAccountScope(saved)
    return saved
  })
  function chooseAccount(next: number | null) {
    if (next === accountId) return
    setAccountScope(next)
    setAccountId(next)
    try { window.localStorage.setItem(ACCOUNT_KEY, next ? String(next) : '') } catch { /* storage unavailable */ }
    // The account list itself is the same for every account.
    void queryClient.resetQueries({ predicate: (query) => query.queryKey[0] !== 'accounts' })
  }
  useEffect(() => {
    setArchiveQuery(new URLSearchParams(location.search).get('q') || '')
  }, [location.search])
  useEffect(() => {
    document.title = `${pageName(location.pathname)} · MailPilot`
  }, [location.pathname])
  useEffect(() => {
    if (!toast) return
    const timeout = window.setTimeout(() => setToast(null), 4200)
    return () => window.clearTimeout(timeout)
  }, [toast])
  const dashboard = useQuery({
    queryKey: ['dashboard'],
    queryFn: ({ signal }) => api.dashboard(signal),
    enabled: !demoMode,
    refetchInterval: (query) => ['queued', 'running'].includes(query.state.data?.latest_job?.status ?? '') ? 2000 : false,
  })
  const accountsQuery = useQuery({ queryKey: ['accounts'], queryFn: ({ signal }) => api.accounts(signal), enabled: !demoMode })
  const accounts = Array.isArray(accountsQuery.data) ? accountsQuery.data : []
  useEffect(() => {
    // Always show one account: the saved one, or the first when it was removed or never chosen.
    const list = accountsQuery.data
    if (!Array.isArray(list)) return
    if (list.length === 0) { if (accountId !== null) chooseAccount(null); return }
    if (accountId === null || !list.some((account) => account.id === accountId)) chooseAccount(list[0].id)
  }, [accountId, accountsQuery.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const gmailStatusQuery = useQuery({
    queryKey: ['gmail-status'],
    queryFn: ({ signal }) => api.gmailStatus(signal),
    enabled: !demoMode,
    refetchInterval: () => ['queued', 'running'].includes(dashboard.data?.latest_job?.status ?? '') ? 2000 : false,
  })
  const connectMutation = useMutation({
    mutationFn: api.connectGmail,
    onSuccess: (result) => {
      pendingGmailJob.current = { jobId: result.job_id, kind: 'connect' }
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
  const syncMutation = useMutation({
    mutationFn: (options: SyncRequestOptions) => api.syncGmail(options),
    onSuccess: (result) => {
      pendingGmailJob.current = { jobId: result.job_id, kind: 'sync' }
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
    },
  })
  useEffect(() => {
    const pending = pendingGmailJob.current
    const job = dashboard.data?.latest_job
    if (!pending || !job || job.id !== pending.jobId) return
    if (job.status === 'failed' || job.status === 'paused') {
      pendingGmailJob.current = null
      void queryClient.invalidateQueries({ queryKey: ['gmail-status'] })
      void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
      return
    }
    if (job.status !== 'completed') return

    pendingGmailJob.current = null
    void queryClient.invalidateQueries({ queryKey: ['gmail-status'] })
    void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
    if (pending.kind === 'connect') {
      setToast('Gmail connected successfully.')
      navigate('/')
      return
    }
    // Import only copies emails; the message says how many wait for analysis.
    setToast(job.failed_items > 0
      ? `Import saved its progress; ${job.failed_items} emails will retry when you continue.`
      : job.message ?? 'Import finished.')
  }, [dashboard.data?.latest_job, navigate, queryClient])
  const data = demoMode ? demoDashboard : dashboard.data
  const gmailStatus = demoMode ? undefined : gmailStatusQuery.data
  const latestJob = dashboard.data?.latest_job
  const latestJobId = latestJob?.id
  const latestJobStatus = latestJob?.status
  const stats = data?.stats
  const counts = {
    priority: stats?.important_emails ?? 0,
    unread: stats?.unread_emails ?? 0,
    cleanup: stats?.cleanup_proposals ?? 0,
    knowledge: stats?.pending_knowledge_reviews ?? 0,
  }
  const workspaceStatus = {
    job: data?.latest_job,
    lastImportAt: data?.last_successful_sync_at,
    unanalyzed: stats?.unclassified_emails ?? 0,
    connected: demoMode || !!gmailStatus?.connected,
  }

  // When a background job finishes, refresh what it may have changed, once.
  const finishedJob = useRef<string | null>(null)
  useEffect(() => {
    if (latestJobId === undefined || ['queued', 'running'].includes(latestJobStatus ?? '')) return
    const marker = `${latestJobId}:${latestJobStatus}`
    if (finishedJob.current === null) { finishedJob.current = marker; return } // first load: data is fresh
    if (finishedJob.current === marker) return
    finishedJob.current = marker
    for (const key of ['explorer', 'emails', 'email', 'email-facets', 'knowledge-summary', 'knowledge-section', 'entities', 'entity', 'accounts', 'settings-status', 'cleanup-proposals', 'cleanup-emails', 'cleanup-hidden', 'cleanup-rules', 'cleanup-history']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }, [latestJobId, latestJobStatus, queryClient])

  return (
    <div className="app-shell">
      <Sidebar counts={counts} status={workspaceStatus} accounts={accounts} accountId={accountId} onChooseAccount={chooseAccount} mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} />
      <div className="main-column">
        <header className="topbar">
          <Button className="icon-button mobile-menu" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={20} /></Button>
          <form className="search-shell" role="search" onSubmit={(event) => { event.preventDefault(); navigate(`/emails${archiveQuery.trim() ? `?q=${encodeURIComponent(archiveQuery.trim())}` : ''}`) }}>
            <Search size={16} aria-hidden="true" />
            <Input aria-label="Search all emails" placeholder="Search emails by subject, sender, or text" value={archiveQuery} onChange={(event) => setArchiveQuery(event.target.value)} />
            {archiveQuery && <button type="button" className="search-clear" aria-label="Clear search" onClick={() => setArchiveQuery('')}><X size={14} /></button>}
          </form>
          <div className="theme-switch" role="radiogroup" aria-label="Color theme">
            {themeOptions.map(({ value, label, Icon }) => (
              <button key={value} type="button" role="radio" aria-checked={theme === value} aria-label={label} title={label} className={theme === value ? 'theme-switch-active' : ''} onClick={() => setTheme(value)}>
                <Icon size={15} aria-hidden="true" />
              </button>
            ))}
          </div>
        </header>
        {demoMode && <div className="demo-ribbon"><span className="demo-dot" /> Demo preview · sample content only · no Gmail data</div>}
        <main id="main-content" className="page-content">
          <Outlet context={{
            dashboard,
            data,
            demoMode,
            gmailStatus,
            connectGmail: connectMutation,
            syncGmail: syncMutation,
            accountId,
            accounts,
          }} />
        </main>
      </div>
      {toast && <div className="app-toast" role="status" aria-live="polite"><CheckCircle2 size={19} /><span>{toast}</span><Button onClick={() => setToast(null)} aria-label="Dismiss notification"><X size={16} /></Button></div>}
    </div>
  )
}
