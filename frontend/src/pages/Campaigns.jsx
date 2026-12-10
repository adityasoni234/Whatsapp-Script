import { useEffect, useState } from 'react'
import { Download, Pause, Play, Plus, RotateCcw, Send, Square, Trash2 } from 'lucide-react'
import AuthImage from '../components/AuthImage.jsx'
import { api } from '../services/api.js'
import { useApi, useLive } from '../hooks/useLive.jsx'
import { usePrivacy } from '../hooks/usePrivacy.jsx'
import { Alert, CampaignBadge, Empty, Field, Modal, PageHeader, Pagination, Progress, RecipientBadge, Spinner, StatCard, useToast } from '../components/ui.jsx'
import { formatDate, formatDuration } from '../utils/format.js'

export default function Campaigns() {
  const { campaigns: live } = useLive()
  const { data: list, reload } = useApi(() => api.get('/campaigns'), [])
  const [selected, setSelected] = useState(null)
  const [creating, setCreating] = useState(false)
  const [preset, setPreset] = useState(null)

  const merged = (list || []).map((c) => live[c.id] || c)
  const hasNew = Object.keys(live).some((id) => !(list || []).find((c) => String(c.id) === id))
  useEffect(() => { if (hasNew) reload() }, [hasNew, reload])
  useEffect(() => { if (!selected && merged.length) setSelected(merged[0].id) }, [merged, selected])
  const current = merged.find((c) => c.id === selected)

  return (
    <>
      <PageHeader title="Campaigns" subtitle="One contact at a time, through the normal WhatsApp Web interface. Nothing is sent until you explicitly approve a campaign."
        actions={<button className="btn-primary" onClick={() => setCreating(true)}><Plus size={16} />New campaign</button>} />
      {!merged.length ? (
        <div className="card"><Empty icon={Send} title="No campaigns yet">Create a campaign from a template. You’ll review every message before approving.</Empty></div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
          <div className="card self-start overflow-hidden">
            <ul className="divide-y divide-slate-100">
              {merged.map((c) => (
                <li key={c.id}><button onClick={() => setSelected(c.id)} className={`block w-full px-4 py-3 text-left hover:bg-slate-50 ${selected === c.id ? 'bg-brand-50' : ''}`}>
                  <div className="flex items-center justify-between gap-2"><span className="truncate text-sm font-medium text-slate-900">{c.name}</span></div>
                  <div className="mt-1 flex items-center justify-between"><CampaignBadge status={c.status} /><span className="text-xs text-slate-400">{formatDate(c.created_at)}</span></div>
                </button></li>
              ))}
            </ul>
          </div>
          {current && <CampaignDetail key={current.id} campaign={current} onRunAgain={() => { setPreset({ name: `${current.name} (again)`, template_name: current.template_name }); setCreating(true) }} onChanged={reload} onDeleted={() => { setSelected(null); reload() }} />}
        </div>
      )}
      <NewCampaign open={creating} preset={preset} onClose={() => { setCreating(false); setPreset(null) }} onCreated={(c) => { setCreating(false); setSelected(c.id); reload() }} />
    </>
  )
}

function NewCampaign({ open, preset, onClose, onCreated }) {
  const toast = useToast()
  const { data: templates } = useApi(() => api.get('/templates'), [])
  const { data: settings } = useApi(() => api.get('/settings'), [])
  const [f, setF] = useState({ name: '', template_id: '', interval_seconds: '', skip_already_messaged: true, use_cards: false })
  const [problems, setProblems] = useState([])
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open || !preset || !templates) return
    const t = templates.find((x) => x.name === preset.template_name)
    setF((o) => ({ ...o, name: preset.name, template_id: t ? String(t.id) : '', skip_already_messaged: false }))
  }, [open, preset, templates])

  async function create() {
    setBusy(true); setProblems([])
    try {
      const c = await api.post('/campaigns', { name: f.name, template_id: Number(f.template_id), interval_seconds: f.interval_seconds ? Number(f.interval_seconds) : null, skip_already_messaged: f.skip_already_messaged, use_cards: f.use_cards })
      toast('Campaign created — review it before approving'); onCreated(c)
    } catch (e) { setProblems(e.problems?.length ? e.problems : [e.message]) }
    setBusy(false)
  }
  return (
    <Modal open={open} onClose={onClose} title="New campaign" footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!f.template_id || busy} onClick={create}>{busy && <Spinner />}Validate &amp; create</button></>}>
      <div className="space-y-4">
        <Field label="Campaign name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Spring event invitations" /></Field>
        <Field label="Template">
          <select className="input" value={f.template_id} onChange={(e) => setF({ ...f, template_id: e.target.value })}>
            <option value="">Select a template…</option>
            {templates?.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </Field>
        <Field label="Interval between messages (seconds)" hint={`Fixed delay after each send. Minimum ${settings?.min_interval_seconds ?? 15}s; default ${settings?.interval_seconds ?? 30}s. Keep it conservative.`}>
          <input className="input" type="number" min={settings?.min_interval_seconds ?? 15} value={f.interval_seconds} placeholder={String(settings?.interval_seconds ?? 30)} onChange={(e) => setF({ ...f, interval_seconds: e.target.value })} />
        </Field>
        <label className="flex items-start gap-2 text-sm text-slate-800"><input type="checkbox" className="mt-1" checked={f.use_cards} onChange={(e) => setF({ ...f, use_cards: e.target.checked })} /><span><b>Send each person their own card</b> — matched by mobile number from the <i>Personal Cards</i> page. Contacts with no card are skipped. (The template’s image is not used.)</span></label>
        <label className="flex items-start gap-2 text-sm text-slate-600"><input type="checkbox" className="mt-1" checked={f.skip_already_messaged} onChange={(e) => setF({ ...f, skip_already_messaged: e.target.checked })} />Skip numbers that already received this exact message (duplicate protection)</label>
        {problems.length > 0 && <Alert tone="red" title="Cannot create campaign">{problems.join('. ')}</Alert>}
      </div>
    </Modal>
  )
}

function CampaignDetail({ campaign: c, onChanged, onDeleted, onRunAgain }) {
  const toast = useToast()
  const { phone } = usePrivacy()
  const { whatsapp } = useLive()
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [approving, setApproving] = useState(false)
  const [busy, setBusy] = useState(false)
  const { data: recs, reload: reloadRecs } = useApi(() => api.get(`/campaigns/${c.id}/recipients?status=${status}&page=${page}&page_size=25`), [c.id, status, page, c.sent, c.failed, c.pending, c.uncertain, c.status])

  async function act(path, msg) {
    setBusy(true)
    try { await api.post(`/campaigns/${c.id}${path}`); msg && toast(msg); onChanged(); reloadRecs() } catch (e) { toast(e.message, 'red') }
    setBusy(false)
  }
  const dl = (fmt) => api.download(`/campaigns/${c.id}/report?format=${fmt}`, `campaign_${c.id}.${fmt}`).catch((e) => toast(e.message, 'red'))
  const st = c.status

  return (
    <div className="min-w-0 space-y-5">
      <div className="card p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h2 className="text-lg font-semibold text-slate-900">{c.name}</h2><p className="text-sm text-slate-500">Template: {c.template_name || '—'} · {c.interval_seconds}s between messages{c.cards_mode ? ' · personal card per person' : c.has_image ? ' · with image' : ''}</p></div>
          <CampaignBadge status={st} />
        </div>
        {c.halt_reason && <div className="mt-4"><Alert tone={st === 'FAILED' ? 'red' : 'amber'} title={st === 'FAILED' ? 'Campaign failed' : st === 'STOPPED' ? 'Campaign stopped' : 'Campaign paused'}>{c.halt_reason}</Alert></div>}
        {c.uncertain > 0 && <div className="mt-3"><Alert tone="amber" title={`${c.uncertain} message(s) with an uncertain outcome`}>The send button was clicked but WhatsApp didn’t show proof. These are <b>never retried automatically</b> — open the chat in WhatsApp and check before contacting them again.</Alert></div>}

        <div className="mt-5"><Progress value={c.progress} /></div>
        <div className="mt-1 flex justify-between text-xs text-slate-500">
          <span>{Math.round(c.progress * 100)}% processed{c.pausing ? ' · pausing after the current contact…' : ''}</span>
          <span>{st === 'RUNNING' ? `≈ ${formatDuration(c.eta_seconds)} remaining` : ''}</span>
        </div>
        {c.current && st === 'RUNNING' && <div className="mt-3 rounded-xl bg-slate-50 px-3 py-2 text-sm text-slate-600">Current: <b>{c.current.name || phone(c.current.phone)}</b> · {c.current.step}…</div>}

        <div className="mt-5 flex flex-wrap gap-2">
          {st === 'AWAITING_APPROVAL' && <button className="btn-primary" disabled={busy || c.pending === 0} onClick={() => setApproving(true)}><Play size={16} />Review &amp; approve</button>}
          {st === 'RUNNING' && <button className="btn-secondary" disabled={busy || c.pausing} onClick={() => act('/pause', 'Pausing after the current contact')}><Pause size={16} />Pause</button>}
          {st === 'PAUSED' && <button className="btn-primary" disabled={busy || !whatsapp.connected} onClick={() => act('/resume', 'Resumed after re-checking WhatsApp')}><Play size={16} />Resume</button>}
          {(st === 'RUNNING' || st === 'PAUSED' || st === 'AWAITING_APPROVAL') && <button className="btn-danger" disabled={busy} onClick={() => act('/stop', 'Campaign stopped')}><Square size={16} />Stop</button>}
          {['STOPPED', 'FAILED', 'COMPLETED', 'PAUSED'].includes(st) && c.retryable > 0 && <button className="btn-secondary" disabled={busy} onClick={() => act('/retry-failed', `${c.retryable} message(s) queued — approve to send`)}><RotateCcw size={16} />Retry {c.retryable} safe failure(s)</button>}
          {['STOPPED', 'FAILED', 'COMPLETED'].includes(st) && <button className="btn-secondary" disabled={busy} onClick={onRunAgain}><RotateCcw size={16} />Run again</button>}
          <div className="ml-auto flex gap-2">
            <button className="btn-secondary" onClick={() => dl('csv')}><Download size={16} />CSV</button>
            <button className="btn-secondary" onClick={() => dl('xlsx')}><Download size={16} />XLSX</button>
            {!['RUNNING', 'PAUSED'].includes(st) && <button className="btn-ghost !text-red-600" onClick={async () => { if (window.confirm('Delete this campaign and its history?')) { try { await api.del(`/campaigns/${c.id}`); onDeleted() } catch (e) { toast(e.message, 'red') } } }} aria-label="Delete campaign"><Trash2 size={16} /></button>}
          </div>
        </div>
        {st === 'PAUSED' && !whatsapp.connected && <p className="mt-3 text-sm text-amber-700">Reconnect WhatsApp before resuming.</p>}
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <StatCard label="Total" value={c.total} /><StatCard label="Eligible" value={c.eligible} /><StatCard label="Pending" value={c.pending} tone="blue" />
        <StatCard label="Sent" value={c.sent} tone="green" /><StatCard label="Failed" value={c.failed} tone="red" /><StatCard label="Skipped" value={c.skipped} />
      </div>

      <div className="card">
        <div className="flex items-center justify-between border-b border-slate-100 p-4">
          <h3 className="font-semibold text-slate-900">Recipients</h3>
          <select className="input !w-auto" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}>
            <option value="">All statuses</option>
            {['PENDING', 'IN_PROGRESS', 'SENT_CONFIRMED', 'DELIVERED_VISIBLE', 'READ_VISIBLE', 'FAILED', 'UNCERTAIN', 'SKIPPED'].map((s) => <option key={s} value={s}>{s.replace('_', ' ').toLowerCase()}</option>)}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full"><thead className="bg-slate-50"><tr>{c.cards_mode && <th className="th">Card</th>}<th className="th">Contact</th><th className="th">Phone</th><th className="th">Status</th><th className="th">Detail</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {recs?.items.map((r) => (
                <tr key={r.id}>{c.cards_mode && <td className="td">{r.has_card ? <AuthImage path={`/campaigns/${c.id}/recipients/${r.id}/card`} alt={`Card for ${r.contact_name}`} className="h-14 w-10 rounded border border-slate-200 object-cover" /> : <span className="text-slate-300">—</span>}</td>}<td className="td font-medium">{r.contact_name || '—'}</td><td className="td tabular-nums">{phone(r.phone)}</td><td className="td"><RecipientBadge status={r.status} /></td>
                  <td className="td max-w-xs truncate text-slate-500" title={r.error_detail || r.skip_reason || r.ui_confirmation || ''}>{r.error_detail || r.skip_reason || r.ui_confirmation || ''}{r.retry_count > 0 && ` · retry ${r.retry_count}`}</td></tr>
              ))}
              {recs && recs.items.length === 0 && <tr><td colSpan={5}><Empty title="No recipients match" /></td></tr>}
            </tbody></table>
        </div>
        {recs && <Pagination page={page} pageSize={25} total={recs.total} onChange={setPage} />}
      </div>

      <ApproveModal open={approving} onClose={() => setApproving(false)} campaign={c} connected={whatsapp.connected}
        onApproved={() => { setApproving(false); onChanged() }} />
    </div>
  )
}

function ApproveModal({ open, onClose, campaign: c, connected, onApproved }) {
  const toast = useToast()
  const { phone } = usePrivacy()
  const [ok, setOk] = useState(false)
  const [busy, setBusy] = useState(false)
  const { data } = useApi(() => (open ? api.get(`/campaigns/${c.id}/recipients?status=PENDING&page_size=3`) : Promise.resolve(null)), [open, c.id])
  useEffect(() => { if (!open) setOk(false) }, [open])

  async function approve() {
    setBusy(true)
    try { await api.post(`/campaigns/${c.id}/approve`, { confirm: true, expected_pending: c.pending }); toast('Campaign approved and started'); onApproved() } catch (e) { toast(e.message, 'red') }
    setBusy(false)
  }
  return (
    <Modal open={open} onClose={onClose} title="Approve campaign" wide
      footer={<><button className="btn-secondary" onClick={onClose}>Not yet</button><button className="btn-primary" disabled={!ok || !connected || busy} onClick={approve}>{busy && <Spinner />}Approve &amp; start sending</button></>}>
      <div className="space-y-4 text-sm">
        <div className="grid grid-cols-3 gap-3">
          <StatCard label="Will send to" value={c.pending} tone="green" />
          <StatCard label="Skipped" value={c.skipped} hint="invalid / no consent / unresolved" />
          <StatCard label="Est. time" value={formatDuration(c.pending * (c.interval_seconds + 10))} hint={`${c.interval_seconds}s interval`} />
        </div>
        <div>
          <div className="label">First messages{c.cards_mode ? ' (each person gets their own card first, then this text)' : c.has_image ? ' (each is sent with the template image)' : ''}</div>
          <div className="space-y-2">
            {data?.items.map((r) => (
              <div key={r.id} className="rounded-xl bg-[#e7f5dc] p-3"><div className="mb-1 text-xs text-slate-500">{r.contact_name} · {phone(r.phone)}</div><div className="whitespace-pre-wrap">{r.message}</div></div>
            ))}
          </div>
        </div>
        {!connected && <Alert tone="red" title="WhatsApp is not connected">Connect WhatsApp before approving.</Alert>}
        <Alert tone="amber" title="Before you approve">Messages are sent one at a time through WhatsApp Web, and each chat is verified first. Sending stops automatically if anything unexpected appears. Only message people who have agreed to hear from you.</Alert>
        <label className="flex items-start gap-2 text-slate-700"><input type="checkbox" className="mt-1" checked={ok} onChange={(e) => setOk(e.target.checked)} />I have reviewed the messages and recipients, and I approve sending {c.pending} message(s).</label>
      </div>
    </Modal>
  )
}
