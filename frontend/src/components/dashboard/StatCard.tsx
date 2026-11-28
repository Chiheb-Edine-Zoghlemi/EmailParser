import type { LucideIcon } from 'lucide-react'

interface StatCardProps {
  label: string
  value: number | string
  detail: string
  icon: LucideIcon
  tone: 'violet' | 'blue' | 'amber' | 'green' | 'rose'
}

export function StatCard({ label, value, detail, icon: Icon, tone }: StatCardProps) {
  return (
    <article className="stat-card">
      <div className={`stat-icon stat-${tone}`}><Icon size={18} strokeWidth={1.9} /></div>
      <div className="stat-meta"><span>{label}</span><strong>{value}</strong></div>
      <div className="stat-detail">{detail}</div>
    </article>
  )
}
