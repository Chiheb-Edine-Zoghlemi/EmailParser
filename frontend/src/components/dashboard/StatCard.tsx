import type { LucideIcon } from 'lucide-react'
import { Link } from 'react-router-dom'

interface StatCardProps {
  label: string
  value: number | string
  detail: string
  icon: LucideIcon
  tone: 'neutral' | 'blue' | 'amber' | 'green' | 'rose'
  /** Where the card leads: the emails behind the number. */
  to?: string
}

export function StatCard({ label, value, detail, icon: Icon, tone, to }: StatCardProps) {
  const body = (
    <>
      <span className="stat-top"><span className="stat-label">{label}</span><span className={`stat-icon stat-${tone}`}><Icon size={16} strokeWidth={1.9} /></span></span>
      <strong className="stat-value">{value}</strong>
      <span className="stat-detail">{detail}</span>
    </>
  )
  return to ? <Link className="stat-card stat-card-link" to={to}>{body}</Link> : <article className="stat-card">{body}</article>
}
