import { useRef, useState } from 'react'
import { Download, FileUp, Plus, Search, ShieldCheck, Trash2, UserX, Users } from 'lucide-react'
import { api } from '../services/api.js'
import { useApi } from '../hooks/useLive.jsx'
import { usePrivacy } from '../hooks/usePrivacy.jsx'
import { Alert, Badge, Empty, Field, Modal, PageHeader, Pagination, Spinner, StatCard, useToast } from '../components/ui.jsx'

const FIELDS = [['name', 'Name'], ['phone', 'Phone number *']]
const FILTERS = [['', 'All'], ['eligible', 'Eligible'], ['invalid', 'Invalid numbers'], ['no_consent', 'No consent'], ['excluded', 'Excluded']]

export default function Contacts() {
  const toast = useToast()
  const { phone } = usePrivacy()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [picked, setPicked] = useState(new Set())
  const { data, loading, error, reload } = useApi(() => api.get(`/contacts?search=${encodeURIComponent(search)}&status=${status}&page=${page}&page_size=50`), [search, status, page])
  const [importOpen, setImportOpen] = useState(false)
  const [addOpen, setAddOpen] = useState(false)
  const [attest, setAttest] = useState(false)

  const items = data?.items || []
  const toggle = (id) => setPicked((p) => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n })
  const allPicked = items.length > 0 && items.every((c) => picked.has(c.id))

  async function bulk(action, extra = {}) {
    try {
      const r = await api.post('/contacts/bulk', { ids: [...picked], action, ...extra })
      toast(`${r.affected} contact(s) updated`)
      setPicked(new Set()); setAttest(false); reload()
    } catch (e) { toast(e.message, 'red') }
  }
  async function patch(c, body) {
    try { await api.patch(`/contacts/${c.id}`, body); reload() } catch (e) { toast(e.message, 'red') }
  }

  return (
    <>
      <PageHeader title="Contacts" subtitle="Import a CSV/Excel file or add contacts manually. Only contacts with a valid number and recorded consent can be messaged."
        actions={<>
          <button className="btn-secondary" onClick={() => api.download('/contacts/export-invalid', 'invalid_contacts.csv').catch((e) => toast(e.message, 'red'))}><Download size={16} />Export invalid</button>
          <button className="btn-secondary" onClick={() => setAddOpen(true)}><Plus size={16} />Add contact</button>
          <button className="btn-primary" onClick={() => setImportOpen(true)}><FileUp size={16} />Import file</button>
        </>} />

      {data && (
        <div className="mb-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
          <StatCard label="Total" value={data.stats.total} icon={Users} />
          <StatCard label="Eligible" value={data.stats.eligible} tone="green" icon={ShieldCheck} />
          <StatCard label="Invalid numbers" value={data.stats.invalid} tone="red" icon={UserX} />
          <StatCard label="No consent" value={data.stats.no_consent} tone="amber" icon={UserX} />
        </div>
      )}

      <div className="card">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="relative min-w-[200px] flex-1">
            <Search size={15} className="absolute left-3 top-2.5 text-slate-400" />
            <input className="input !pl-9" placeholder="Search name or phone…" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1) }} />
          </div>
          <select className="input !w-auto" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}>
            {FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>

        {picked.size > 0 && (
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2.5 text-sm">
            <b>{picked.size} selected</b>
            <button className="btn-secondary !py-1" onClick={() => bulk('select')}>Include</button>
            <button className="btn-secondary !py-1" onClick={() => bulk('exclude')}>Exclude</button>
            <button className="btn-secondary !py-1" onClick={() => bulk('opt_out')}>Mark opted-out</button>
            <button className="btn-secondary !py-1" onClick={() => bulk('revoke_consent')}>Revoke consent</button>
            <button className="btn-secondary !py-1" onClick={() => setAttest('open')}>Record consent…</button>
            <button className="btn-secondary !py-1 !text-red-600" onClick={() => window.confirm(`Delete ${picked.size} contact(s)?`) && bulk('delete')}><Trash2 size={14} />Delete</button>
          </div>
        )}

        {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> : error ? <div className="p-4"><Alert tone="red">{error.message}</Alert></div> : items.length === 0 ? (
          <Empty icon={Users} title="No contacts">Import a CSV/XLSX file or add a contact manually.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-slate-50"><tr>
                <th className="th w-10"><input type="checkbox" aria-label="Select all" checked={allPicked} onChange={() => setPicked(allPicked ? new Set() : new Set(items.map((c) => c.id)))} /></th>
                <th className="th">Name</th><th className="th">Phone</th><th className="th">Consent</th><th className="th">Status</th><th className="th">Send</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/60">
                    <td className="td"><input type="checkbox" aria-label={`Select ${c.name}`} checked={picked.has(c.id)} onChange={() => toggle(c.id)} /></td>
                    <td className="td"><div className="font-medium text-slate-900">{c.name || '—'}</div><div className="text-xs text-slate-400">{c.email}</div></td>
                    <td className="td tabular-nums">{c.phone_valid ? phone(c.phone_e164) : <span className="text-slate-500">{phone(c.phone_raw) || '—'}</span>}</td>
                    <td className="td">
                      <button onClick={() => patch(c, { consent: !c.consent })} title={c.consent ? `${c.consent_source || ''} — click to revoke` : 'Click to record consent'}>
                        {c.consent ? <Badge tone="green">Opted in</Badge> : <Badge tone="amber">No consent</Badge>}
                      </button>
                    </td>
                    <td className="td">{!c.phone_valid ? <Badge tone="red" >{c.invalid_reason || 'Invalid'}</Badge> : c.opted_out ? <Badge tone="red">Opted out</Badge> : <Badge tone="slate">Valid</Badge>}</td>
                    <td className="td"><input type="checkbox" aria-label="Include in campaigns" checked={c.selected} disabled={!c.phone_valid} onChange={() => patch(c, { selected: !c.selected })} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && <Pagination page={page} pageSize={50} total={data.total} onChange={setPage} />}
      </div>

      <ImportModal open={importOpen} onClose={() => setImportOpen(false)} onDone={() => { setImportOpen(false); reload() }} />
      <AddModal open={addOpen} onClose={() => setAddOpen(false)} onDone={() => { setAddOpen(false); reload() }} />
      <Modal open={attest === 'open'} onClose={() => setAttest(false)} title="Record consent"
        footer={<><button className="btn-secondary" onClick={() => setAttest(false)}>Cancel</button><button className="btn-primary" onClick={() => bulk('grant_consent', { attest: true })}>Record consent for {picked.size}</button></>}>
        <p className="text-sm text-slate-600">By continuing you attest that each of the {picked.size} selected contacts has opted in to receive WhatsApp messages from you. This attestation is stored with each contact. Do not message people who have not agreed to hear from you.</p>
      </Modal>
    </>
  )
}

function ImportModal({ open, onClose, onDone }) {
  const toast = useToast()
  const ref = useRef(null)
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [mapping, setMapping] = useState({})
  const [country, setCountry] = useState('')
  const [attest, setAttest] = useState(false)
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const { data: settings } = useApi(() => api.get('/settings'), [])

  const reset = () => { setFile(null); setPreview(null); setResult(null); setMapping({}); setAttest(false) }
  async function pick(f) {
    if (!f) return
    setFile(f); setBusy(true)
    try {
      const form = new FormData(); form.append('file', f)
      const p = await api.upload('/contacts/import/preview', form)
      setPreview(p); setMapping(p.mapping)
    } catch (e) { toast(e.message, 'red'); reset() }
    setBusy(false)
  }
  async function run() {
    setBusy(true)
    try {
      const form = new FormData()
      form.append('file', file); form.append('mapping', JSON.stringify(mapping))
      form.append('country', country || settings?.default_country || 'IN')
      form.append('attest_consent', attest ? 'true' : 'false')
      setResult(await api.upload('/contacts/import', form))
    } catch (e) { toast(e.message, 'red') }
    setBusy(false)
  }
  const close = () => { const done = !!result; reset(); done ? onDone() : onClose() }

  return (
    <Modal open={open} onClose={close} title="Import contacts" wide
      footer={result ? <button className="btn-primary" onClick={close}>Done</button> : <>
        <button className="btn-secondary" onClick={close}>Cancel</button>
        <button className="btn-primary" disabled={!preview || !mapping.phone || busy} onClick={run}>{busy && <Spinner />}Import {preview?.rows ?? ''} rows</button></>}>
      {result ? (
        <div className="space-y-3 text-sm">
          <Alert tone="green" title="Import finished">{result.imported} of {result.total_rows} rows imported.</Alert>
          <ul className="list-disc pl-5 text-slate-600">
            <li>{result.invalid} with an invalid phone number (kept so you can export and fix them)</li>
            <li>{result.duplicates_in_file} duplicates inside the file, {result.duplicates_existing} already in your contacts (skipped)</li>
            <li>{result.consent_granted} rows marked as opted-in by the file’s consent column</li>
          </ul>
          {result.consent_granted === 0 && <Alert tone="amber">No consent column was found or filled. Contacts can’t be messaged until you record consent for them.</Alert>}
        </div>
      ) : !preview ? (
        <div className="grid place-items-center rounded-2xl border-2 border-dashed border-slate-200 p-10 text-center">
          <FileUp className="mb-2 text-slate-400" />
          <p className="text-sm text-slate-600">CSV or XLSX · max 5 MB · max 10,000 rows</p>
          <input ref={ref} type="file" accept=".csv,.xlsx" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
          <button className="btn-primary mt-4" onClick={() => ref.current?.click()} disabled={busy}>{busy && <Spinner />}Choose file</button>
        </div>
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-slate-500"><b>{file.name}</b> · {preview.rows} rows. We matched your columns automatically — adjust if needed.</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {FIELDS.map(([key, label]) => (
              <Field key={key} label={label}>
                <select className="input" value={mapping[key] || ''} onChange={(e) => setMapping({ ...mapping, [key]: e.target.value || null })}>
                  <option value="">— none —</option>
                  {preview.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </Field>
            ))}
          </div>
          <p className="text-sm text-slate-500">Numbers can be written like <b>9876543210</b> — they are treated as Indian (+91) numbers automatically.</p>
          <label className="flex items-start gap-2 text-sm text-slate-700"><input type="checkbox" className="mt-1" checked={attest} onChange={(e) => setAttest(e.target.checked)} />I confirm everyone in this file has agreed to receive WhatsApp messages from me.</label>
          {!attest && <Alert tone="amber">Without this confirmation, contacts are imported with <b>no consent</b> and can’t be messaged until you record it.</Alert>}
          <div className="overflow-x-auto rounded-xl border border-slate-100">
            <table className="w-full text-xs"><thead className="bg-slate-50"><tr>{preview.columns.map((c) => <th key={c} className="th">{c}</th>)}</tr></thead>
              <tbody>{preview.sample.map((r, i) => <tr key={i} className="border-t border-slate-100">{preview.columns.map((c) => <td key={c} className="px-4 py-2">{String(r[c] ?? '')}</td>)}</tr>)}</tbody></table>
          </div>
        </div>
      )}
    </Modal>
  )
}

function AddModal({ open, onClose, onDone }) {
  const toast = useToast()
  const empty = { name: '', phone: '', consent: false }
  const [f, setF] = useState(empty)
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  async function save() {
    try { await api.post('/contacts', f); setF(empty); toast('Contact added'); onDone() } catch (e) { toast(e.message, 'red') }
  }
  return (
    <Modal open={open} onClose={onClose} title="Add contact" footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button><button className="btn-primary" disabled={!f.phone.trim()} onClick={save}>Save</button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name"><input className="input" value={f.name} onChange={set('name')} /></Field>
        <Field label="Phone number *"><input className="input" placeholder="9876543210" value={f.phone} onChange={set('phone')} /></Field>
      </div>
      <label className="mt-4 flex items-start gap-2 text-sm text-slate-600"><input type="checkbox" className="mt-1" checked={f.consent} onChange={set('consent')} />This person has opted in to receive WhatsApp messages from me.</label>
    </Modal>
  )
}
