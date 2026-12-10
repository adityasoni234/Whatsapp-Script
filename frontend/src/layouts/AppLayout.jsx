import { useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { CalendarClock, CreditCard, FileText, History, LayoutDashboard, Link2, LogOut, OctagonX, Send, Settings, Users } from 'lucide-react'
import { useLive } from '../hooks/useLive.jsx'
import { api, hasSession } from '../services/api.js'
import { Badge, Modal, useToast } from '../components/ui.jsx'

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/connect', label: 'Connect WhatsApp', icon: Link2 },
  { to: '/contacts', label: 'Contacts', icon: Users },
  { to: '/templates', label: 'Message Templates', icon: FileText },
  { to: '/cards', label: 'Personal Cards', icon: CreditCard },
  { to: '/campaigns', label: 'Campaigns', icon: Send },
  { to: '/history', label: 'Campaign History', icon: History },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export function ConnectionBadge() {
  const { whatsapp, online } = useLive()
  if (!online) return <Badge tone="red">Backend offline</Badge>
  const map = { CONNECTED: ['green', 'WhatsApp connected'], WAITING_QR: ['amber', 'Waiting for QR scan'], LOADING: ['blue', 'Loading WhatsApp Web'], LAUNCHING: ['blue', 'Starting browser'], ERROR: ['red', 'Connection error'], DISCONNECTED: ['slate', 'WhatsApp disconnected'] }
  const [tone, label] = map[whatsapp.state] || ['slate', whatsapp.state]
  return <Badge tone={tone}><span className={`h-1.5 w-1.5 rounded-full ${tone === 'green' ? 'bg-emerald-500' : tone === 'amber' ? 'bg-amber-500' : tone === 'red' ? 'bg-red-500' : 'bg-slate-400'}`} />{label}</Badge>
}

export default function AppLayout() {
  const { campaigns } = useLive()
  const toast = useToast()
  const [confirming, setConfirming] = useState(false)
  const active = Object.values(campaigns).find((c) => c.status === 'RUNNING')

  async function emergencyStop() {
    try {
      const r = await api.post('/campaigns/stop-all')
      toast(r.stopped.length ? `Stopped campaign${r.stopped.length > 1 ? 's' : ''} ${r.stopped.join(', ')}` : 'Nothing was running', r.stopped.length ? 'amber' : 'blue')
    } catch (e) { toast(e.message, 'red') }
    setConfirming(false)
  }

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-slate-200 bg-white px-3 py-5 md:flex">
        <div className="mb-6 flex items-center gap-2 px-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-brand-600 text-white"><CalendarClock size={18} /></div>
          <div className="leading-tight"><div className="text-sm font-semibold text-slate-900">Sequential Messenger</div><div className="text-xs text-slate-500">WhatsApp Web · local only</div></div>
        </div>
        <nav className="flex flex-1 flex-col gap-1">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => `flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition ${isActive ? 'bg-brand-50 text-brand-700' : 'text-slate-600 hover:bg-slate-100'}`}>
              <Icon size={17} />{label}
            </NavLink>
          ))}
        </nav>
        <div className="rounded-xl bg-slate-50 p-3 text-xs text-slate-500">All data stays on the computer running the messenger. Messages are only sent after you approve a campaign.</div>
        {hasSession() && localStorage.getItem('wa-email') && <div className="mt-2 truncate px-1 text-xs text-slate-500" title="Each account has its own contacts, campaigns and WhatsApp">Signed in as {localStorage.getItem('wa-email')}</div>}
        {hasSession() && <button className="btn-ghost mt-2 w-full justify-start text-slate-600" onClick={() => api.logout()}><LogOut size={16} />Log out</button>}
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between gap-3 border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur md:px-8">
          <div className="flex items-center gap-3">
            <select className="input !w-auto md:hidden" onChange={(e) => (window.location.href = e.target.value)} value={window.location.pathname} aria-label="Navigate">
              {NAV.map((n) => <option key={n.to} value={n.to}>{n.label}</option>)}
            </select>
            <ConnectionBadge />
            {active && <Badge tone="green">Running: {active.name}</Badge>}
          </div>
          <button className="btn-danger" onClick={() => (active ? setConfirming(true) : emergencyStop())} title="Immediately stop any running campaign">
            <OctagonX size={16} /> STOP
          </button>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-8"><Outlet /></main>
      </div>

      <Modal open={confirming} onClose={() => setConfirming(false)} title="Emergency stop"
        footer={<><button className="btn-secondary" onClick={() => setConfirming(false)}>Keep running</button><button className="btn-danger" onClick={emergencyStop}>Stop now</button></>}>
        <p className="text-sm text-slate-600">This halts <b>{active?.name}</b> at the next safe point (before any further message is sent). A message already being sent will be allowed to finish so its outcome can be recorded. To continue later you will need to approve the campaign again.</p>
      </Modal>
    </div>
  )
}
