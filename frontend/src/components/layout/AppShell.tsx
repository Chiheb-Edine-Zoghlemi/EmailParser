import { Button, Input } from '@material-tailwind/react'
import { MaterialSelect } from '../ui/MaterialSelect'
import { useEffect, useRef, useState } from 'react'
import { Menu, Moon, Sun, Monitor, Search, Bell, CircleHelp, CheckCircle2, X } from 'lucide-react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Sidebar } from './Sidebar'
import { api, type SyncRequestOptions } from '../../services/api'
import { demoDashboard } from '../../services/demo'
import { useTheme, type ThemeChoice } from '../../context/ThemeProvider'

const demoMode = import.meta.env.VITE_DEMO_MODE === 'true'

function pageName(path: string) {
  const names: Record<string, string> = {
    '/': 'Overview', '/priority': 'Priority Inbox', '/emails': 'All Emails',
    '/categories': 'Categories & Explorer', '/keywords': 'Keywords',
    '/senders': 'Companies & Senders', '/documents': 'Receipts & Documents',
    '/cleanup': 'Cleanup Center', '/knowledge': 'Knowledge Center', '/settings': 'Settings',
  }
  return names[path] ?? 'MailPilot'
}

const themeOptions: { value: ThemeChoice; label: string; Icon: typeof Sun }[] = [
  { value: 'light', label: 'Light theme', Icon: Sun },
  { value: 'dark', label: 'Dark theme', Icon: Moon },
  { value: 'system', label: 'System theme', Icon: Monitor },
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
  useEffect(() => {
    setArchiveQuery(new URLSearchParams(location.search).get('q') || '')
  }, [location.search])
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
    if (job.status === 'failed') {
      pendingGmailJob.current = null
      void queryClient.invalidateQueries({ queryKey: ['gmail-status'] })
      void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
      return
    }
    if (job.status !== 'completed') return

    pendingGmailJob.current = null
    void queryClient.invalidateQueries({ queryKey: ['gmail-status'] })
    void queryClient.invalidateQueries({ queryKey: ['settings-status'] })
    setToast(pending.kind === 'connect'
      ? 'Gmail connected successfully.'
      : job.failed_items > 0
        ? `Sync and analysis saved progress; ${job.failed_items} items need retry.`
        : job.message?.toLowerCase().includes('configure gemini')
          ? 'Gmail sync completed. Configure Gemini to analyze imported emails.'
          : 'Gmail sync and analysis completed successfully.')
    navigate('/')
  }, [dashboard.data?.latest_job, navigate, queryClient])
  const data = demoMode ? demoDashboard : dashboard.data
  const gmailStatus = demoMode ? undefined : gmailStatusQuery.data
  const latestJob = dashboard.data?.latest_job
  const latestJobId = latestJob?.id
  const latestJobStatus = latestJob?.status
  const stats = data?.stats
  const themeOption = themeOptions.find((option) => option.value === theme) ?? themeOptions[2]
  const ThemeIcon = themeOption.Icon
  const counts = {
    priority: stats?.important_emails ?? 0,
    unread: stats?.unread_emails ?? 0,
    action: stats?.emails_requiring_action ?? 0,
    cleanup: stats?.cleanup_proposals ?? 0,
    unclassified: stats?.unclassified_emails ?? 0,
    knowledge: stats?.pending_knowledge_reviews ?? 0,
  }

  useEffect(() => {
    if (latestJobId === undefined || ['queued', 'running'].includes(latestJobStatus ?? '')) return
    for (const key of ['explorer', 'emails', 'email', 'knowledge-summary', 'knowledge-section', 'entities', 'entity', 'entity-candidates']) {
      void queryClient.invalidateQueries({ queryKey: [key] })
    }
  }, [latestJobId, latestJobStatus, queryClient])

  return (
    <div className="app-shell">
      <Sidebar counts={counts} mobileOpen={mobileOpen} onClose={() => setMobileOpen(false)} />
      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <Button className="icon-button mobile-menu" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu size={20} /></Button>
            <div className="breadcrumbs"><span>Workspace</span><span className="breadcrumb-divider">/</span><strong>{pageName(location.pathname)}</strong></div>
          </div>
          <div className="topbar-actions">
            <form className="search-shell" onSubmit={(event) => { event.preventDefault(); navigate(`/emails${archiveQuery.trim() ? `?q=${encodeURIComponent(archiveQuery.trim())}` : ''}`) }}>
              <Search size={16} aria-hidden="true" />
              <Input aria-label="Search your archive" placeholder="Search your archive" value={archiveQuery} onChange={(event) => setArchiveQuery(event.target.value)} />
              <kbd>Enter</kbd>
            </form>
            <Button className="icon-button topbar-help" aria-label="Help and documentation" title="Help"><CircleHelp size={18} /></Button>
            <Button className="icon-button notification-button" aria-label="Notifications" title="Notifications"><Bell size={18} /><span /></Button>
            <div className="theme-select-wrap">
              <span className="sr-only">Color theme</span>
              <ThemeIcon size={16} aria-hidden="true" />
              <MaterialSelect ariaLabel="Color theme" value={theme} onValueChange={(value) => setTheme(value as ThemeChoice)} className="theme-select-button" options={themeOptions.map((option) => ({ value: option.value, label: option.label }))} />
            </div>
            <div className="profile-avatar" aria-label="Personal workspace">H</div>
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
          }} />
        </main>
        <footer className="app-footer"><span><span className="local-status-dot" /> Local workspace</span><span>MailPilot AI <b>0.1</b></span></footer>
      </div>
      {toast && <div className="app-toast" role="status" aria-live="polite"><CheckCircle2 size={19} /><span>{toast}</span><Button onClick={() => setToast(null)} aria-label="Dismiss notification"><X size={16} /></Button></div>}
    </div>
  )
}
