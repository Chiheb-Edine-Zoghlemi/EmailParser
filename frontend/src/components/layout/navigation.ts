import {
  Archive,
  Building2,
  FileText,
  Inbox,
  LayoutDashboard,
  Lightbulb,
  Settings2,
  Shapes,
  Sparkles,
  Tag,
  type LucideIcon,
} from 'lucide-react'

export interface NavigationItem {
  label: string
  to: string
  icon: LucideIcon
  countKey?: 'priority' | 'unread' | 'cleanup' | 'knowledge'
}

export interface NavigationGroup {
  label: string
  items: NavigationItem[]
}

export const navigationGroups: NavigationGroup[] = [
  {
    label: 'Mail',
    items: [
      { label: 'Overview', to: '/', icon: LayoutDashboard },
      { label: 'Priority inbox', to: '/priority', icon: Inbox, countKey: 'priority' },
      { label: 'All emails', to: '/emails', icon: Archive, countKey: 'unread' },
    ],
  },
  {
    label: 'Browse',
    items: [
      { label: 'Categories', to: '/categories', icon: Shapes },
      { label: 'Keywords', to: '/keywords', icon: Tag },
      { label: 'Entities', to: '/entities', icon: Building2 },
      { label: 'Documents', to: '/documents', icon: FileText },
    ],
  },
  {
    label: 'Manage',
    items: [
      { label: 'Cleanup', to: '/cleanup', icon: Sparkles, countKey: 'cleanup' },
      { label: 'Knowledge center', to: '/knowledge', icon: Lightbulb, countKey: 'knowledge' },
      { label: 'Settings', to: '/settings', icon: Settings2 },
    ],
  },
]
