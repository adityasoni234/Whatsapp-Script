import { Route, Routes } from 'react-router-dom'
import { LiveProvider } from './hooks/useLive.jsx'
import { PrivacyProvider } from './hooks/usePrivacy.jsx'
import { ToastProvider } from './components/ui.jsx'
import AppLayout from './layouts/AppLayout.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Connect from './pages/Connect.jsx'
import Contacts from './pages/Contacts.jsx'
import Templates from './pages/Templates.jsx'
import Campaigns from './pages/Campaigns.jsx'
import Cards from './pages/Cards.jsx'
import HistoryPage from './pages/History.jsx'
import SettingsPage from './pages/Settings.jsx'
import AuthGate from './components/AuthGate.jsx'

export default function App() {
  return (
    <AuthGate>
    <PrivacyProvider>
      <ToastProvider>
        <LiveProvider>
          <Routes>
            <Route element={<AppLayout />}>
              <Route index element={<Dashboard />} />
              <Route path="connect" element={<Connect />} />
              <Route path="contacts" element={<Contacts />} />
              <Route path="templates" element={<Templates />} />
              <Route path="cards" element={<Cards />} />
              <Route path="campaigns" element={<Campaigns />} />
              <Route path="history" element={<HistoryPage />} />
              <Route path="settings" element={<SettingsPage />} />
              <Route path="*" element={<Dashboard />} />
            </Route>
          </Routes>
        </LiveProvider>
      </ToastProvider>
    </PrivacyProvider>
    </AuthGate>
  )
}
