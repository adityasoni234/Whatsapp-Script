export function maskPhone(phone) {
  if (!phone) return ''
  const digits = String(phone).replace(/\D/g, '')
  if (digits.length <= 4) return `+${digits}`
  return `+${'•'.repeat(digits.length - 4)}${digits.slice(-4)}`
}

export function formatDuration(seconds) {
  if (seconds == null || !isFinite(seconds)) return '—'
  const s = Math.max(0, Math.round(seconds))
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  if (m < 60) return `${m}m ${s % 60}s`
  return `${Math.floor(m / 60)}h ${m % 60}m`
}

export function formatDate(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  return isNaN(d) ? '—' : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

// tone → tailwind classes; label shown to the user. Wording is deliberately conservative about delivery claims.
export const RECIPIENT_STATUS = {
  PENDING: { label: 'Pending', tone: 'slate' },
  IN_PROGRESS: { label: 'In progress', tone: 'blue' },
  SEND_ATTEMPTED: { label: 'Send attempted', tone: 'amber' },
  SENT_CONFIRMED: { label: 'Sent (confirmed in UI)', tone: 'green' },
  DELIVERED_VISIBLE: { label: 'Delivered (visible)', tone: 'green' },
  READ_VISIBLE: { label: 'Read (visible)', tone: 'green' },
  FAILED: { label: 'Failed', tone: 'red' },
  SKIPPED: { label: 'Skipped', tone: 'slate' },
  UNCERTAIN: { label: 'Outcome uncertain', tone: 'amber' },
}

export const CAMPAIGN_STATUS = {
  IDLE: { label: 'Idle', tone: 'slate' },
  VALIDATING: { label: 'Validating', tone: 'blue' },
  AWAITING_APPROVAL: { label: 'Awaiting approval', tone: 'amber' },
  RUNNING: { label: 'Running', tone: 'green' },
  PAUSED: { label: 'Paused', tone: 'amber' },
  STOPPED: { label: 'Stopped', tone: 'red' },
  COMPLETED: { label: 'Completed', tone: 'green' },
  FAILED: { label: 'Failed', tone: 'red' },
}

export const TONES = {
  slate: 'bg-slate-100 text-slate-700 ring-slate-200',
  blue: 'bg-blue-50 text-blue-700 ring-blue-200',
  green: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  amber: 'bg-amber-50 text-amber-800 ring-amber-200',
  red: 'bg-red-50 text-red-700 ring-red-200',
}
