export function DashboardSkeleton() {
  return (
    <div aria-label="Loading dashboard" className="dashboard-skeleton">
      <div className="skeleton skeleton-heading" />
      <div className="skeleton skeleton-search" />
      <div className="stats-grid">{Array.from({ length: 5 }, (_, index) => <div className="skeleton skeleton-stat" key={index} />)}</div>
      <div className="skeleton-grid"><div className="skeleton skeleton-panel" /><div className="skeleton skeleton-panel" /></div>
    </div>
  )
}
