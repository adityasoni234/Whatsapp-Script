import { useRef, useState } from 'react'
import { CreditCard, Trash2, Upload } from 'lucide-react'
import AuthImage from '../components/AuthImage.jsx'
import { api } from '../services/api.js'
import { useApi } from '../hooks/useLive.jsx'
import { usePrivacy } from '../hooks/usePrivacy.jsx'
import { Alert, Empty, PageHeader, Spinner, useToast } from '../components/ui.jsx'

export default function Cards() {
  const toast = useToast()
  const { phone } = usePrivacy()
  const { data, reload } = useApi(() => api.get('/cards'), [])
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const fileRef = useRef(null)

  async function upload(files) {
    if (!files?.length) return
    setBusy(true); setResult(null)
    try {
      const form = new FormData()
      for (const f of files) form.append('files', f)
      setResult(await api.upload('/cards', form)); reload()
    } catch (e) { toast(e.message, 'red') }
    setBusy(false)
    if (fileRef.current) fileRef.current.value = ''
  }

  const unmatched = (data?.cards || []).filter((c) => !c.contact_name)
  return (
    <>
      <PageHeader title="Personal cards" subtitle="One card image per person. Name each file with that person’s mobile number (for example 9876543210.png) — that number is the unique code that decides who receives which card."
        actions={<button className="btn-primary" disabled={busy} onClick={() => fileRef.current?.click()}>{busy ? <Spinner /> : <Upload size={16} />}Upload cards</button>} />
      <input ref={fileRef} type="file" multiple accept="image/png,image/jpeg,image/webp,.zip" className="hidden" onChange={(e) => upload(Array.from(e.target.files || []))} />

      {result && (
        <div className="mb-4 space-y-3">
          <Alert tone={result.rejected.length ? 'amber' : 'green'} title={`${result.saved} added, ${result.replaced} replaced, ${result.rejected.length} rejected`}>
            {result.rejected.length > 0 && <ul className="mt-1 list-disc pl-5">{result.rejected.slice(0, 20).map((r, i) => <li key={i}><b>{r.file}</b> — {r.reason}</li>)}</ul>}
          </Alert>
        </div>
      )}

      {unmatched.length > 0 && <div className="mb-4"><Alert tone="amber" title={`${unmatched.length} card(s) match no contact`}>These numbers aren’t in your Contacts, so they won’t be used: {unmatched.slice(0, 8).map((c) => phone(c.phone)).join(', ')}{unmatched.length > 8 ? '…' : ''}</Alert></div>}
      {data?.contacts_without_card.length > 0 && data.cards.length > 0 && <div className="mb-4"><Alert tone="amber" title={`${data.contacts_without_card.length} contact(s) have no card`}>They will be skipped (never sent a different person’s or a generic card): {data.contacts_without_card.slice(0, 8).map((c) => c.name || phone(c.phone)).join(', ')}{data.contacts_without_card.length > 8 ? '…' : ''}</Alert></div>}

      {!data?.cards.length ? (
        <div className="card"><Empty icon={CreditCard} title="No cards yet">Upload JPG/PNG/WebP files (or a .zip of them) named by mobile number, e.g. <code>9876543210.png</code>.</Empty></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full"><thead className="bg-slate-50"><tr><th className="th">Card</th><th className="th">Mobile number</th><th className="th">Matched contact</th><th className="th" /></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.cards.map((c) => (
                <tr key={c.id}>
                  <td className="td"><AuthImage path={`/cards/${c.id}/file`} alt={`Card for ${c.phone}`} className="h-16 w-12 rounded border border-slate-200 object-cover" /></td>
                  <td className="td tabular-nums">{phone(c.phone)}</td>
                  <td className="td">{c.contact_name ? <span className="font-medium">{c.contact_name}</span> : <span className="text-amber-700">No contact with this number</span>}</td>
                  <td className="td text-right"><button className="btn-ghost !text-red-600" aria-label="Delete card" onClick={async () => { try { await api.del(`/cards/${c.id}`); reload() } catch (e) { toast(e.message, 'red') } }}><Trash2 size={16} /></button></td>
                </tr>
              ))}
            </tbody></table>
        </div>
      )}
    </>
  )
}
