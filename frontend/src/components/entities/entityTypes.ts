import { Building2, Globe, Landmark, ShoppingBag, UserRound, UsersRound, Wrench, type LucideIcon } from 'lucide-react'
import type { RelationshipKind } from '../../types/dashboard'

const typeIcons: Record<string, LucideIcon> = {
  company: Building2,
  brand: ShoppingBag,
  government: Landmark,
  person: UserRound,
  organization: UsersRound,
  service: Wrench,
  other: Globe,
}

export function entityTypeIcon(type: string): LucideIcon {
  return typeIcons[type] ?? Globe
}

export function entityTypeLabel(type: string) {
  return type.charAt(0).toUpperCase() + type.slice(1)
}

export const relationshipLabels: Record<RelationshipKind, string> = {
  purchase: 'Purchase',
  subscription: 'Subscription',
  account: 'Account',
  billing: 'Billing',
  delivery: 'Delivery',
  travel: 'Travel',
  newsletter: 'Newsletter',
  marketing: 'Marketing',
  support: 'Support',
  security: 'Security',
  work: 'Work',
  personal: 'Personal',
  other: 'Other',
}
