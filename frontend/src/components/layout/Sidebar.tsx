import { Button } from '@material-tailwind/react'
import { ArrowRight, LoaderCircle, Mail, ShieldCheck, X } from 'lucide-react'
import { Link, NavLink } from 'react-router-dom'
import type { AccountSummary, JobSummary } from '../../types/dashboard'
import { navigationGroups, type NavigationItem } from './navigation'

type Counts = Record<NonNullable<NavigationItem['countKey']>, number>

export interface WorkspaceStatus {
  job: JobSummary | null | undefined
  lastImportAt: string | null | undefined
  unanalyzed: number
  connected: boolean
}

interface SidebarProps {
  counts: Counts
  status: WorkspaceStatus
  accounts: AccountSummary[]
  accountId: number | null
  onChooseAccount: (accountId: number | null) => void
  mobileOpen: boolean
  onClose: () => void
}

const countTitles: Record<keyof Counts, string> = {
  priority: 'important emails',
  unread: 'unread emails',
  cleanup: 'cleanup groups to review',
  knowledge: 'labels to review',
}

function jobLabel(type: string) {
  if (type === 'gmail_oauth') return 'Connecting Gmail'
  if (type.startsWith('gmail_')) return 'Importing emails'
  if (type === 'ai_classification') return 'Analyzing emails'
  if (type.startsWith('knowledge_organize_')) return `Organizing ${type.replace('knowledge_organize_', '').replace('documents', 'document types')}`
  return 'Working'
}

function relativeTime(value: string | null | undefined) {
  if (!value) return null
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60000)
  if (Number.isNaN(minutes)) return null
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(value))
}

/** What the background workers are doing, and the most useful next step. */
function StatusCard({ status, onNavigate }: { status: WorkspaceStatus; onNavigate: () => void }) {
  const { job } = status
  const running = !!job && ['queued', 'running'].includes(job.status)
  if (running) {
    const processed = job.completed_items + job.failed_items
    const percent = job.total_items ? Math.min(100, Math.round((processed / job.total_items) * 100)) : null
    return (
      <Link to="/settings" className="status-card" onClick={onNavigate}>
        <span className="status-card-title"><LoaderCircle size={14} className="spin" /> {jobLabel(job.job_type)}</span>
        <span className="status-card-track" aria-hidden="true"><span style={{ width: `${percent ?? 12}%` }} className={percent === null ? 'status-card-indeterminate' : ''} /></span>
        <span className="status-card-detail">{percent !== null ? `${percent}% · ` : ''}{job.message ?? 'Working…'}</span>
      </Link>
    )
  }
  if (!status.connected) {
    return <Link to="/settings" className="status-card" onClick={onNavigate}><span className="status-card-title">Connect Gmail to start</span><span className="status-card-detail">Import your mailbox into this private archive. <ArrowRight size={12} /></span></Link>
  }
  if (status.unanalyzed > 0) {
    return <Link to="/settings" className="status-card status-card-attention" onClick={onNavigate}><span className="status-card-title">{status.unanalyzed.toLocaleString()} emails to analyze</span><span className="status-card-detail">Start analysis in Settings <ArrowRight size={12} /></span></Link>
  }
  const imported = relativeTime(status.lastImportAt)
  return (
    <Link to="/settings" className="status-card" onClick={onNavigate}>
      <span className="status-card-title"><span className="local-status-dot" /> Up to date</span>
      <span className="status-card-detail">{imported ? `Last import ${imported}` : 'Nothing imported yet'}</span>
    </Link>
  )
}

/** Choose which mailbox every page shows. */
function AccountSwitcher({ accounts, accountId, onChoose }: { accounts: AccountSummary[]; accountId: number | null; onChoose: (accountId: number | null) => void }) {
  const total = accounts.reduce((sum, account) => sum + account.email_count, 0)
  const options = [
    { id: null, label: 'All accounts', detail: total, initial: '∗' },
    ...accounts.map((account) => ({ id: account.id, label: account.email, detail: account.email_count, initial: account.email.charAt(0).toUpperCase() })),
  ]
  return (
    <div className="nav-group">
      <div className="nav-label">Accounts</div>
      <div className="account-switcher" role="radiogroup" aria-label="Show emails from">
        {options.map((option) => {
          const selected = option.id === accountId
          return (
            <button key={option.id ?? 'all'} type="button" role="radio" aria-checked={selected} className={`account-option ${selected ? 'account-option-active' : ''}`} onClick={() => onChoose(option.id)} title={option.label}>
              <span className="account-option-avatar" aria-hidden="true">{option.initial}</span>
              <span className="account-option-label">{option.label}</span>
              <span className="nav-count">{option.detail.toLocaleString()}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

export function Sidebar({ counts, status, accounts, accountId, onChooseAccount, mobileOpen, onClose }: SidebarProps) {
  return (
    <>
      {mobileOpen && <Button className="sidebar-backdrop" aria-label="Close navigation" onClick={onClose} />}
      <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`} aria-label="Main navigation">
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true"><Mail size={16} strokeWidth={2.2} /></div>
          <span className="brand-name">MailPilot</span>
          <Button className="icon-button mobile-close" onClick={onClose} aria-label="Close navigation"><X size={18} /></Button>
        </div>

        <nav className="nav-groups">
          {accounts.length > 0 && <AccountSwitcher accounts={accounts} accountId={accountId} onChoose={(id) => { onChooseAccount(id); onClose() }} />}
          {navigationGroups.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-label">{group.label}</div>
              <div className="nav-list">
                {group.items.map((item) => {
                  const Icon = item.icon
                  const count = item.countKey ? counts[item.countKey] : 0
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === '/'}
                      onClick={onClose}
                      className={({ isActive }) => `nav-item ${isActive ? 'nav-item-active' : ''}`}
                    >
                      <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
                      <span className="nav-item-label">{item.label}</span>
                      {item.countKey && count > 0 && <span className="nav-count" title={`${count.toLocaleString()} ${countTitles[item.countKey]}`}>{count > 999 ? '999+' : count.toLocaleString()}</span>}
                    </NavLink>
                  )
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <StatusCard status={status} onNavigate={onClose} />
          <div className="sidebar-privacy"><ShieldCheck size={13} /> Stored on this device</div>
        </div>
      </aside>
    </>
  )
}
