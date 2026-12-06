import { AlertCircle, RotateCcw } from 'lucide-react'

/** Shown instead of an empty state when data could not be loaded, so "nothing here" and "could not load" never look alike. */
export function LoadError({ what, error, onRetry, compact = false }: { what: string; error: Error | null; onRetry?: () => void; compact?: boolean }) {
  return (
    <div className={compact ? 'panel-empty load-error' : 'email-explorer-empty email-explorer-error load-error'} role="alert">
      <AlertCircle size={compact ? 18 : 22} />
      <b>Could not load {what}</b>
      <span>{error?.message || 'Check that the MailPilot API is running.'}</span>
      {onRetry && <button type="button" className="subtle-link load-error-retry" onClick={onRetry}><RotateCcw size={13} /> Try again</button>}
    </div>
  )
}
