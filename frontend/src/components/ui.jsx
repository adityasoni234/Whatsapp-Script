import { createContext, useCallback, useContext, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, Loader2, X } from 'lucide-react'
import { CAMPAIGN_STATUS, RECIPIENT_STATUS, TONES } from '../utils/format.js'

export function Badge({ tone = 'slate', children }) {
  return <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}>{children}</span>
}

export const RecipientBadge = ({ status }) => {
  const m = RECIPIENT_STATUS[status] || { label: status, tone: 'slate' }
  return <Badge tone={m.tone}>{m.label}</Badge>
}

export const CampaignBadge = ({ status }) => {
  const m = CAMPAIGN_STATUS[status] || { label: status, tone: 'slate' }
  return <Badge tone={m.tone}>{m.label}</Badge>
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 max-w-2xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  )
}

export function StatCard({ label, value, icon: Icon, tone = 'slate', hint }) {
  const color = { slate: 'text-slate-500 bg-slate-100', green: 'text-emerald-600 bg-emerald-50', red: 'text-red-600 bg-red-50', amber: 'text-amber-600 bg-amber-50', blue: 'text-blue-600 bg-blue-50' }[tone]
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</span>
        {Icon && <span className={`rounded-lg p-1.5 ${color}`}><Icon size={16} /></span>}
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums text-slate-900">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  )
}

export function Progress({ value, tone = 'brand' }) {
  const pct = Math.round(Math.min(Math.max(value || 0, 0), 1) * 100)
  return (
    <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
      <div className={`h-full rounded-full transition-all duration-500 ${tone === 'brand' ? 'bg-brand-500' : 'bg-amber-500'}`} style={{ width: `${pct}%` }} />
    </div>
  )
}

export function Spinner({ className = '' }) { return <Loader2 className={`animate-spin ${className}`} size={16} /> }

export function Empty({ icon: Icon, title, children }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {Icon && <div className="mb-3 rounded-2xl bg-slate-100 p-3 text-slate-400"><Icon size={22} /></div>}
      <div className="font-medium text-slate-700">{title}</div>
      {children && <div className="mt-1 max-w-sm text-sm text-slate-500">{children}</div>}
    </div>
  )
}

export function Alert({ tone = 'blue', title, children }) {
  const styles = { blue: 'border-blue-200 bg-blue-50 text-blue-900', amber: 'border-amber-200 bg-amber-50 text-amber-900', red: 'border-red-200 bg-red-50 text-red-900', green: 'border-emerald-200 bg-emerald-50 text-emerald-900' }
  const Icon = { blue: Info, amber: AlertTriangle, red: AlertTriangle, green: CheckCircle2 }[tone]
  return (
    <div className={`flex gap-3 rounded-xl border p-3.5 text-sm ${styles[tone]}`} role={tone === 'red' ? 'alert' : 'status'}>
      <Icon size={18} className="mt-0.5 shrink-0" />
      <div className="min-w-0">{title && <div className="font-medium">{title}</div>}<div className={title ? 'mt-0.5 opacity-90' : ''}>{children}</div></div>
    </div>
  )
}

export function Modal({ open, onClose, title, children, footer, wide }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div role="dialog" aria-modal="true" aria-label={title} className={`card max-h-[90vh] w-full overflow-y-auto ${wide ? 'max-w-3xl' : 'max-w-lg'}`}>
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5">
          <h2 className="font-semibold text-slate-900">{title}</h2>
          <button className="btn-ghost !p-1.5" onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="p-5">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-slate-100 px-5 py-3.5">{footer}</div>}
      </div>
    </div>
  )
}

const ToastCtx = createContext(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((message, tone = 'green') => {
    const id = Math.random().toString(36).slice(2)
    setItems((i) => [...i, { id, message, tone }])
    setTimeout(() => setItems((i) => i.filter((x) => x.id !== id)), 5000)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[60] flex w-80 flex-col gap-2" aria-live="polite">
        {items.map((t) => <Alert key={t.id} tone={t.tone}>{t.message}</Alert>)}
      </div>
    </ToastCtx.Provider>
  )
}

export function Pagination({ page, pageSize, total, onChange }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
      <span>{total} total</span>
      <div className="flex items-center gap-2">
        <button className="btn-secondary !py-1" disabled={page <= 1} onClick={() => onChange(page - 1)}>Previous</button>
        <span>Page {page} of {pages}</span>
        <button className="btn-secondary !py-1" disabled={page >= pages} onClick={() => onChange(page + 1)}>Next</button>
      </div>
    </div>
  )
}

export function Field({ label, children, hint }) {
  return <label className="block"><span className="label">{label}</span>{children}{hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}</label>
}
