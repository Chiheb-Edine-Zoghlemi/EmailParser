import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { DashboardPage } from '../pages/DashboardPage'
import { PlaceholderPage } from '../pages/PlaceholderPage'
import { SettingsPage } from '../pages/SettingsPage'
import { KnowledgePage } from '../pages/KnowledgePage'
import { EmailExplorerPage } from '../pages/EmailExplorerPage'
import { ArchiveExplorerPage } from '../pages/ArchiveExplorerPage'
import { CleanupPage } from '../pages/CleanupPage'
import { EntitiesPage } from '../pages/EntitiesPage'
import { EntityPage } from '../pages/EntityPage'

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        {/* Keyed so switching between the two starts with fresh filters. */}
        <Route path="priority" element={<EmailExplorerPage key="priority" />} />
        <Route path="emails" element={<EmailExplorerPage key="emails" />} />
        <Route path="categories" element={<ArchiveExplorerPage key="categories" />} />
        <Route path="keywords" element={<ArchiveExplorerPage key="keywords" />} />
        {/* Senders now live under each entity. */}
        <Route path="senders" element={<Navigate to="/entities" replace />} />
        <Route path="entities" element={<EntitiesPage />} />
        <Route path="entities/:entityId" element={<EntityPage />} />
        <Route path="documents" element={<ArchiveExplorerPage key="documents" />} />
        <Route path="cleanup" element={<CleanupPage />} />
        <Route path="knowledge" element={<KnowledgePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<PlaceholderPage section="Page not found" phase="" />} />
      </Route>
    </Routes>
  )
}
