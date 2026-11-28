import { ArrowLeft, CircleDashed, LockKeyhole } from 'lucide-react'
import { Link } from 'react-router-dom'

export function PlaceholderPage({ section, phase }: { section: string; phase: string }) {
  return (
    <section className="placeholder-page">
      <div className="placeholder-icon"><CircleDashed size={22} /></div>
      <span className="eyebrow"><span className="eyebrow-mark" /> MAILPILOT FOUNDATION</span>
      <h1>{section}</h1>
      <p>This section is part of the planned MailPilot experience. It will be enabled as the foundation phases are completed.</p>
      <div className="placeholder-status"><LockKeyhole size={16} /><span><b>{phase || 'Unknown phase'}</b><small>Feature not implemented yet</small></span></div>
      <Link className="subtle-link placeholder-back" to="/"><ArrowLeft size={15} /> Back to overview</Link>
    </section>
  )
}
