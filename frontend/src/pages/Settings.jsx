import { useEffect, useState } from 'react'
import { Save, Trash2 } from 'lucide-react'
import { api } from '../services/api.js'
import { useApi } from '../hooks/useLive.jsx'
import { usePrivacy } from '../hooks/usePrivacy.jsx'
import { Alert, Field, Modal, PageHeader, Spinner, useToast } from '../components/ui.jsx'

export default function SettingsPage() {
  const toast = useToast()
  const { mask, setMask } = usePrivacy()
  const { data, loading, reload } = useApi(() => api.get('/settings'), [])
  const [f, setF] = useState(null)
  const [del, setDel] = useState(false)
  const [text, setText] = useState('')
  const [withSession, setWithSession] = useState(true)
  useEffect(() => { if (data) setF(data) }, [data])
  if (loading || !f) return <div className="flex justify-center py-20"><Spinner /></div>

  async function save() {
    try { await api.put('/settings', { default_country: f.default_country, interval_seconds: Number(f.interval_seconds), daily_limit: Number(f.daily_limit) }); toast('Settings saved'); reload() } catch (e) { toast(e.message, 'red') }
  }
  async function wipe() {
    try { await api.post('/data/delete', { confirm: text, include_browser_session: withSession }); toast('All data deleted'); setDel(false); setText(''); setTimeout(() => window.location.assign('/'), 800) } catch (e) { toast(e.message, 'red') }
  }

  return (
    <>
      <PageHeader title="Settings" subtitle="Conservative defaults protect your WhatsApp account. There is no random delay or evasion logic by design." />
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="card space-y-4 p-5">
          <h2 className="font-semibold text-slate-900">Sending</h2>
          <Field label="Default country for phone numbers (ISO)" hint="Applied when a number has no country code."><input className="input uppercase" maxLength={2} value={f.default_country} onChange={(e) => setF({ ...f, default_country: e.target.value.toUpperCase() })} /></Field>
          <Field label="Default interval between messages (seconds)" hint={`Minimum ${f.min_interval_seconds}s. A fixed delay is applied after every send.`}><input className="input" type="number" min={f.min_interval_seconds} value={f.interval_seconds} onChange={(e) => setF({ ...f, interval_seconds: e.target.value })} /></Field>
          <Field label="Daily send-attempt limit" hint="Campaigns pause automatically when this many messages have been attempted today."><input className="input" type="number" min={1} value={f.daily_limit} onChange={(e) => setF({ ...f, daily_limit: e.target.value })} /></Field>
          <button className="btn-primary" onClick={save}><Save size={16} />Save settings</button>
        </div>

        <div className="space-y-6">
          <div className="card p-5">
            <h2 className="font-semibold text-slate-900">Privacy</h2>
            <label className="mt-3 flex items-start gap-2 text-sm text-slate-600"><input type="checkbox" className="mt-1" checked={mask} onChange={(e) => setMask(e.target.checked)} />Mask phone numbers on screen (shows only the last 4 digits). Useful when screen-sharing.</label>
          </div>
          <div className="card border-red-200 p-5">
            <h2 className="font-semibold text-red-700">Delete all data</h2>
            <p className="mt-1 text-sm text-slate-600">Permanently removes contacts, templates, campaigns, history and settings from this computer, and optionally your saved WhatsApp Web login.</p>
            <button className="btn-danger mt-4" onClick={() => setDel(true)}><Trash2 size={16} />Delete all data…</button>
          </div>
        </div>
      </div>

      <Modal open={del} onClose={() => setDel(false)} title="Delete all data" footer={<><button className="btn-secondary" onClick={() => setDel(false)}>Cancel</button><button className="btn-danger" disabled={text !== 'DELETE'} onClick={wipe}>Delete permanently</button></>}>
        <div className="space-y-3 text-sm">
          <Alert tone="red">This cannot be undone. Make sure you’ve exported any reports you need.</Alert>
          <label className="flex items-center gap-2 text-slate-600"><input type="checkbox" checked={withSession} onChange={(e) => setWithSession(e.target.checked)} />Also remove the saved WhatsApp Web session (you will need to scan the QR again)</label>
          <Field label='Type "DELETE" to confirm'><input className="input" value={text} onChange={(e) => setText(e.target.value)} /></Field>
        </div>
      </Modal>
    </>
  )
}
