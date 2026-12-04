import {
  Archive,
  BarChart3,
  BriefcaseBusiness,
  Building2,
  FileText,
  Inbox,
  Lightbulb,
  Settings2,
  Shapes,
  Sparkles,
  Tag,
  UsersRound,
  type LucideIcon,
} from 'lucide-react'

export interface NavigationItem {
  label: string
  to: string
  icon: LucideIcon
  countKey?: 'priority' | 'unread' | 'cleanup' | 'unclassified' | 'knowledge'
  extraCountKey?: 'action' | 'unclassified'
}

export const navigationItems: NavigationItem[] = [
  { label: 'Overview', to: '/', icon: BarChart3 },
  { label: 'Priority Inbox', to: '/priority', icon: Inbox, countKey: 'priority', extraCountKey: 'action' },
  { label: 'All Emails', to: '/emails', icon: Archive, countKey: 'unread', extraCountKey: 'unclassified' },
  { label: 'Categories & Explorer', to: '/categories', icon: Shapes },
  { label: 'Keywords', to: '/keywords', icon: Tag },
  { label: 'Companies & Senders', to: '/senders', icon: Building2 },
  { label: 'Entities', to: '/entities', icon: UsersRound },
  { label: 'Documents', to: '/documents', icon: FileText },
  { label: 'Cleanup Center', to: '/cleanup', icon: Sparkles, countKey: 'cleanup' },
  { label: 'Knowledge Center', to: '/knowledge', icon: Lightbulb, countKey: 'knowledge' },
  { label: 'Settings', to: '/settings', icon: Settings2 },
]

export const footerNavigation: NavigationItem = {
  label: 'Workspaces',
  to: '/settings',
  icon: BriefcaseBusiness,
}
