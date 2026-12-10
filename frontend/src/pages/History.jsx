import { useState } from 'react'
import { AlertTriangle, Download, History as HistoryIcon, Search } from 'lucide-react'
import { api } from '../services/api.js'
import { useApi } from '../hooks/useLive.jsx'
import { usePrivacy } from '../hooks/usePrivacy.jsx'
import { Alert, Empty, PageHeader, Pagination, RecipientBadge, Spinner, useToast } from '../components/ui.jsx'
import { formatDate } from '../utils/format.js'

const STATUSES = ['SENT_CONFIRMED', 'DELIVERED_VISIBLE', 'READ_VISIBLE', 'FAILED', 'UNCERTAIN', 'SEND_ATTEMPTED', 'SKIPPED', 'IN_PROGRESS']

export default function HistoryPage() {
  const toast = useToast()
  const { phone } = usePrivacy()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [campaign, setCampaign] = useState('')
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState(null)
  const qs = `search=${encodeURIComponent(search)}&status=${status}${campaign ? `&campaign_id=${campaign}` : ''}`
  const { data, loading, error } = useApi(() => api.get(`/history/messages?${qs}&page=${page}&page_size=50`), [qs, page])
  const { data: campaigns } = useApi(() => api.get('/campaigns'), [])
  const { data: dups } = useApi(() => api.get('/history/duplicates'), [])
  const { data: events } = useApi(() => (open ? api.get(`/campaigns/${open.campaign_id}/recipients/${open.id}/events`) : Promise.resolve(null)), [open?.id])

  return (
    <>
      <PageHeader title="Campaign History" subtitle="Every send attempt with the evidence WhatsApp’s interface showed. “Delivered/Read” appear only if the tick icons were visible at the time."
        actions={<>
          <button className="btn-secondary" onClick={() => api.download(`/history/export?format=csv&${qs}`, 'history.csv').catch((e) => toast(e.message, 'red'))}><Download size={16} />CSV</button>
          <button className="btn-secondary" onClick={() => api.download(`/history/export?format=xlsx&${qs}`, 'history.xlsx').catch((e) => toast(e.message, 'red'))}><Download size={16} />XLSX</button>
        </>} />

      {dups?.length > 0 && (
        <div className="mb-5"><Alert tone="amber" title={`${dups.length} number(s) received the same message more than once`}>
          {dups.slice(0, 5).map((d) => <div key={d.phone}><span className="tabular-nums">{phone(d.phone)}</span> × {d.attempts} (campaigns {[...new Set(d.items.map((i) => i.campaign_id))].join(', ')})</div>)}
        </Alert></div>
      )}

      <div className="card">
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="relative min-w-[200px] flex-1"><Search size={15} className="absolute left-3 top-2.5 text-slate-400" />
            <input className="input !pl-9" placeholder="Search name, number or message text…" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1) }} /></div>
          <select className="input !w-auto" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }}><option value="">All statuses</option>{STATUSES.map((s) => <option key={s} value={s}>{s.replaceAll('_', ' ').toLowerCase()}</option>)}</select>
          <select className="input !w-auto" value={campaign} onChange={(e) => { setCampaign(e.target.value); setPage(1) }}><option value="">All campaigns</option>{campaigns?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        </div>
        {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> : error ? <div className="p-4"><Alert tone="red">{error.message}</Alert></div> : !data.items.length ? <Empty icon={HistoryIcon} title="No history yet">Sent and attempted messages appear here.</Empty> : (
          <div className="overflow-x-auto"><table className="w-full">
            <thead className="bg-slate-50"><tr><th className="th">When</th><th className="th">Contact</th><th className="th">Status</th><th className="th">Message</th><th className="th">Retries</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((r) => (
                <tr key={r.id} className="cursor-pointer hover:bg-slate-50/60" onClick={() => setOpen(open?.id === r.id ? null : r)}>
                  <td className="td whitespace-nowrap text-slate-500">{formatDate(r.attempted_at || r.completed_at)}</td>
                  <td className="td"><div className="font-medium">{r.contact_name || '—'}</div><div className="text-xs tabular-nums text-slate-400">{phone(r.phone)} · campaign {r.campaign_id}</div></td>
                  <td className="td"><RecipientBadge status={r.status} />{r.status === 'UNCERTAIN' && <AlertTriangle size={14} className="ml-1 inline text-amber-600" />}</td>
                  <td className="td max-w-sm truncate text-slate-600">{r.message}</td>
                  <td className="td tabular-nums">{r.retry_count}</td>
                </tr>
              ))}
            </tbody></table></div>
        )}
        {open && (
          <div className="border-t border-slate-100 bg-slate-50 p-5 text-sm">
            <div className="mb-2 font-medium text-slate-900">{open.contact_name} · {phone(open.phone)}</div>
            <div className="whitespace-pre-wrap rounded-xl bg-white p-3 text-slate-700 ring-1 ring-slate-200">{open.message}</div>
            {open.ui_confirmation && <p className="mt-3 text-slate-600"><b>UI evidence:</b> {open.ui_confirmation}</p>}
            {open.error_detail && <p className="mt-1 text-red-700"><b>{open.error_code}:</b> {open.error_detail}</p>}
            <ul className="mt-3 space-y-1 text-xs text-slate-500">{events?.map((e, i) => <li key={i}>{formatDate(e.at)} — {e.status}{e.detail ? ` (${e.detail})` : ''}</li>)}</ul>
          </div>
        )}
        {data && <Pagination page={page} pageSize={50} total={data.total} onChange={setPage} />}
      </div>
    </>
  )
}
