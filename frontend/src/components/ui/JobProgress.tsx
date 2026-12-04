import { Activity } from 'lucide-react'
import type { JobSummary } from '../../types/dashboard'

interface JobProgressProps {
  job: JobSummary | null | undefined
  /** Shown before the job reports its first message. */
  startingMessage: string
  /** Read by screen readers as the progress bar's name. */
  label: string
  completedLabel?: string
}

export function JobProgress({ job, startingMessage, label, completedLabel = 'saved' }: JobProgressProps) {
  const total = job?.total_items ?? 0
  const processed = (job?.completed_items ?? 0) + (job?.failed_items ?? 0)
  const percent = total ? Math.min(100, Math.round((processed / total) * 100)) : 0
  return (
    <div className="analysis-progress" role="status" aria-live="polite">
      <div className="analysis-progress-heading"><div><Activity size={14} /><span>{job?.message ?? startingMessage}</span></div>{total > 0 && <b>{percent}%</b>}</div>
      <div className="analysis-progress-track" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={Math.max(total, 1)} aria-valuenow={Math.min(processed, total)}><span style={{ width: `${total ? percent : 8}%` }} /></div>
      {total > 0 && <div className="analysis-progress-counts"><span>{processed.toLocaleString()} of {total.toLocaleString()} processed</span><span>{(job?.completed_items ?? 0).toLocaleString()} {completedLabel} · {(job?.failed_items ?? 0).toLocaleString()} need retry</span></div>}
    </div>
  )
}
