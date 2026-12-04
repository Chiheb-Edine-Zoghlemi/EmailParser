import { Route, Routes } from 'react-router-dom'
import { AppShell } from '../components/layout/AppShell'
import { DashboardPage } from '../pages/DashboardPage'
import { PlaceholderPage } from '../pages/PlaceholderPage'
import { SettingsPage } from '../pages/SettingsPage'
import { KnowledgePage } from '../pages/KnowledgePage'
import { EmailExplorerPage } from '../pages/EmailExplorerPage'
import { ArchiveExplorerPage } from '../pages/ArchiveExplorerPage'
import { CleanupPage } from '../pages/CleanupPage'
import { EntitiesPage } from '../pages/EntitiesPage'

export function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="priority" element={<EmailExplorerPage />} />
        <Route path="emails" element={<EmailExplorerPage />} />
        <Route path="categories" element={<ArchiveExplorerPage />} />
        <Route path="keywords" element={<ArchiveExplorerPage />} />
        <Route path="senders" element={<ArchiveExplorerPage />} />
        <Route path="entities" element={<EntitiesPage />} />
        <Route path="documents" element={<ArchiveExplorerPage />} />
        <Route path="cleanup" element={<CleanupPage />} />
        <Route path="knowledge" element={<KnowledgePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<PlaceholderPage section="Page not found" phase="" />} />
      </Route>
    </Routes>
  )
}
