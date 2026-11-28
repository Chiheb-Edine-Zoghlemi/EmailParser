import { Button } from '@material-tailwind/react'
import { ChevronLeft, Mail, ShieldCheck, X } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { navigationItems } from './navigation'

interface Counts {
  priority: number
  unread: number
  action: number
  cleanup: number
  unclassified: number
  knowledge: number
}

interface SidebarProps {
  counts: Counts
  mobileOpen: boolean
  onClose: () => void
}

export function Sidebar({ counts, mobileOpen, onClose }: SidebarProps) {
  return (
    <>
      {mobileOpen && <Button className="sidebar-backdrop" aria-label="Close navigation" onClick={onClose} />}
      <aside className={`sidebar ${mobileOpen ? 'sidebar-open' : ''}`} aria-label="Main navigation">
        <div className="brand-row">
          <div className="brand-mark" aria-hidden="true"><Mail size={19} strokeWidth={2.5} /></div>
          <div className="brand-copy">
            <span className="brand-name">mailpilot<span>ai</span></span>
            <span className="brand-caption">YOUR EMAIL, IN ORDER</span>
          </div>
          <Button className="icon-button mobile-close" onClick={onClose} aria-label="Close navigation"><X size={19} /></Button>
        </div>

        <div className="workspace-switcher">
          <div className="workspace-avatar">H</div>
          <div className="workspace-copy"><strong>Personal archive</strong><span>Local workspace</span></div>
          <ChevronLeft className="workspace-chevron" size={15} />
        </div>

        <div className="nav-label">WORKSPACE</div>
        <nav className="nav-list">
          {navigationItems.map((item) => {
            const Icon = item.icon
            const count = item.countKey ? counts[item.countKey] : undefined
            const extraCount = item.extraCountKey ? counts[item.extraCountKey] : undefined
            const countLabel = item.countKey === 'priority' ? 'important emails' : item.countKey === 'unread' ? 'unread emails' : 'emails'
            const extraLabel = item.extraCountKey === 'action' ? 'emails requiring action' : 'unclassified emails'
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                onClick={onClose}
                className={({ isActive }) => `nav-item ${isActive ? 'nav-item-active' : ''}`}
              >
                <Icon size={18} strokeWidth={1.8} aria-hidden="true" />
                <span className="nav-item-label">{item.label}</span>
                {count !== undefined && count > 0 && <span className="nav-count" title={`${count} ${countLabel}`}>{count > 99 ? '99+' : count}</span>}
                {extraCount !== undefined && extraCount > 0 && <span className="nav-count nav-count-secondary" title={`${extraCount} ${extraLabel}`}>{extraCount > 99 ? '99+' : extraCount}</span>}
              </NavLink>
            )
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="privacy-card">
            <div className="privacy-icon"><ShieldCheck size={17} /></div>
            <div><strong>Private by design</strong><span>Your archive stays local.</span></div>
          </div>
          <div className="sidebar-version">MAILPILOT AI <span>·</span> FOUNDATION</div>
        </div>
      </aside>
    </>
  )
}
