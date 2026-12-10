import { Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Clock, Hourglass, ListChecks, SkipForward, Users, XCircle } from 'lucide-react'
import { api } from '../services/api.js'
import { useApi, useLive } from '../hooks/useLive.jsx'
import { usePrivacy } from '../hooks/usePrivacy.jsx'
import { Alert, CampaignBadge, PageHeader, Progress, Spinner, StatCard } from '../components/ui.jsx'
import { formatDuration } from '../utils/format.js'
import { ConnectionBadge } from '../layouts/AppLayout.jsx'

export default function Dashboard() {
  const { data, loading, error } = useApi(() => api.get('/dashboard'), [])
  const { whatsapp, campaigns } = useLive()
  const { phone } = usePrivacy()
  if (loading) return <div className="flex justify-center py-20"><Spinner /></div>
  if (error) return <Alert tone="red" title="Could not load dashboard">{error.message}</Alert>

  const live = data.campaign && campaigns[data.campaign.id] ? campaigns[data.campaign.id] : data.campaign
  const t = data.totals

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Overview of your WhatsApp Web connection and the most recent campaign." actions={<ConnectionBadge />} />

      {!whatsapp.connected && (
        <div className="mb-6"><Alert tone="amber" title="WhatsApp is not connected">
          Messages can only be sent while WhatsApp Web is connected. <Link className="font-medium underline" to="/connect">Connect now</Link>
        </Alert></div>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Total contacts" value={t.contacts} icon={Users} />
        <StatCard label="Eligible contacts" value={t.eligible_contacts} icon={ListChecks} tone="green" hint="Valid number + consent + selected" />
        <StatCard label="Sent (all time)" value={t.messages_sent} icon={CheckCircle2} tone="green" hint="Confirmed in the WhatsApp UI" />
        <StatCard label="Attempts today" value={`${t.sent_today} / ${t.daily_limit}`} icon={Clock} tone="blue" hint="Daily safety limit" />
      </div>

      <div className="card mt-6 p-5">
        {!live ? (
          <div className="py-6 text-center text-sm text-slate-500">No campaigns yet. <Link className="font-medium text-brand-700 underline" to="/campaigns">Create your first campaign</Link>.</div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div><div className="text-xs font-medium uppercase tracking-wide text-slate-500">Latest campaign</div>
                <Link to="/campaigns" className="text-lg font-semibold text-slate-900 hover:underline">{live.name}</Link></div>
              <CampaignBadge status={live.status} />
            </div>
            {live.halt_reason && <div className="mt-3"><Alert tone={live.status === 'FAILED' ? 'red' : 'amber'} title="Campaign halted">{live.halt_reason}</Alert></div>}
            <div className="mt-4"><Progress value={live.progress} /></div>
            <div className="mt-1 flex justify-between text-xs text-slate-500">
              <span>{Math.round(live.progress * 100)}% processed</span>
              <span>{live.status === 'RUNNING' ? `≈ ${formatDuration(live.eta_seconds)} remaining` : ''}</span>
            </div>
            {live.current && live.status === 'RUNNING' && (
              <div className="mt-3 rounded-xl bg-slate-50 px-3 py-2 text-sm text-slate-600">
                Now: <b>{live.current.name || phone(live.current.phone)}</b> · {live.current.step}…
              </div>
            )}
            <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
              <StatCard label="Eligible" value={live.eligible} icon={Users} />
              <StatCard label="Pending" value={live.pending} icon={Hourglass} tone="blue" />
              <StatCard label="Sent" value={live.sent} icon={CheckCircle2} tone="green" />
              <StatCard label="Failed" value={live.failed} icon={XCircle} tone="red" />
              <StatCard label="Uncertain" value={live.uncertain} icon={AlertTriangle} tone="amber" />
              <StatCard label="Skipped" value={live.skipped} icon={SkipForward} />
            </div>
          </>
        )}
      </div>
    </>
  )
}
