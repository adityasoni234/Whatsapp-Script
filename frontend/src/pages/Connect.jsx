import { useEffect, useState } from 'react'
import { Copy, LogOut, MonitorSmartphone, QrCode, ShieldCheck, Smartphone } from 'lucide-react'
import AuthImage from '../components/AuthImage.jsx'
import { useApi } from '../hooks/useLive.jsx'
import { api } from '../services/api.js'
import { useLive } from '../hooks/useLive.jsx'
import { Alert, PageHeader, Spinner, useToast } from '../components/ui.jsx'
import { ConnectionBadge } from '../layouts/AppLayout.jsx'

export default function Connect() {
  const { whatsapp, setWhatsapp } = useLive()
  const toast = useToast()
  const [busy, setBusy] = useState(false)

  async function call(path, okMsg) {
    setBusy(true)
    try { setWhatsapp(await api.post(path)); okMsg && toast(okMsg) } catch (e) { toast(e.message, 'red') }
    setBusy(false)
  }

  const s = whatsapp.state
  const [qrTick, setQrTick] = useState(0)
  const { data: remote } = useApi(() => api.get('/remote'), [])
  useEffect(() => {
    if (s !== 'WAITING_QR') return undefined
    const t = setInterval(() => setQrTick((n) => n + 1), 3000)   // WhatsApp rotates the QR about every 20 s
    return () => clearInterval(t)
  }, [s])
  const running = s !== 'DISCONNECTED'

  return (
    <>
      <PageHeader title="Connect WhatsApp" subtitle="A visible Chromium window opens WhatsApp Web. You log in by scanning the QR code yourself — this app never sees or asks for your credentials." actions={<ConnectionBadge />} />

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="card p-6 lg:col-span-2">
          <ol className="space-y-5 text-sm">
            <Step n={1} done={running} title="Open WhatsApp Web">
              A browser window will open on this computer. Keep it open while campaigns run; do not use it for other chats during a send.
            </Step>
            <Step n={2} done={s === 'CONNECTED'} active={s === 'WAITING_QR'} title="Scan the QR code">
              On your phone: WhatsApp → Settings → Linked devices → Link a device. Your login is stored only in this app’s local browser profile, so you stay connected after restarts.
            </Step>
            <Step n={3} done={s === 'CONNECTED'} title="Ready">
              {s === 'CONNECTED' ? <>Connected{whatsapp.account ? <> as <b className="tabular-nums">{whatsapp.account}</b></> : ' (account number not available)'}.</> : 'Connection status updates automatically.'}
            </Step>
          </ol>

          <div className="mt-7 flex flex-wrap gap-2">
            <button className="btn-primary" onClick={() => call('/whatsapp/connect')} disabled={busy || s === 'CONNECTED' || s === 'LAUNCHING'}>
              {busy ? <Spinner /> : <MonitorSmartphone size={16} />}{running ? 'Bring browser to front' : 'Launch WhatsApp Web'}
            </button>
            <button className="btn-secondary" onClick={() => call('/whatsapp/disconnect', 'Browser closed. Your login is kept for next time.')} disabled={busy || !running}>
              <LogOut size={16} /> Disconnect WhatsApp
            </button>
          </div>
          {whatsapp.detail && <p className="mt-4 text-sm text-slate-500">{whatsapp.detail}</p>}
        </div>

        <div className="space-y-4">
          <div className="card p-5 text-sm text-slate-600">
            <div className="mb-2 flex items-center gap-2 font-medium text-slate-900"><Smartphone size={16} className="text-brand-600" /> Use from other devices</div>
            {remote?.link ? (
              <>
                <p>{remote.login_required ? 'Open this address on your phone or any PC and log in with your username and password.' : 'Open this private link on your phone or any PC. It contains a secret key, so keep it to yourself. (Create a login to use a username and password instead.)'}</p>
                <input readOnly className="input mt-2 text-xs" value={remote.link} onFocus={(e) => e.target.select()} />
                <button className="btn-secondary mt-2" onClick={() => { navigator.clipboard?.writeText(remote.link); toast('Link copied') }}><Copy size={14} />Copy link</button>
              </>
            ) : <p>Run <code>./tunnel.sh</code> on this computer to get a private link that works from anywhere.</p>}
          </div>
          <div className="card p-5 text-sm text-slate-600">
            <div className="mb-2 flex items-center gap-2 font-medium text-slate-900"><ShieldCheck size={16} className="text-brand-600" /> Privacy &amp; safety</div>
            <ul className="list-disc space-y-1.5 pl-5">
              <li>Your session never leaves this computer.</li>
              <li>WhatsApp itself never asks for your password here — you scan its QR code.</li>
              <li>If WhatsApp shows a warning, CAPTCHA or restriction, campaigns stop immediately.</li>
              <li>“Disconnect” closes the browser but keeps your login. To log out completely use <i>Settings → Delete all data</i>.</li>
            </ul>
          </div>
          {s === 'WAITING_QR' && (
            <div className="card p-5 text-center">
              <div className="mb-2 flex items-center justify-center gap-2 text-sm font-medium text-slate-900"><QrCode size={16} />Scan to log in</div>
              <AuthImage path="/whatsapp/qr" version={qrTick} alt="WhatsApp login QR code" className="mx-auto w-56 rounded-lg border border-slate-200" />
              <p className="mt-2 text-xs text-slate-500">WhatsApp → Settings → Linked devices → Link a device. This is the live QR from the computer running the messenger, so it works from any device.</p>
            </div>
          )}
          {s === 'ERROR' && <Alert tone="red" title="Connection problem">{whatsapp.detail}</Alert>}
        </div>
      </div>
    </>
  )
}

function Step({ n, title, done, active, children }) {
  return (
    <li className="flex gap-4">
      <div className={`grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-semibold ${done ? 'bg-brand-600 text-white' : active ? 'bg-amber-500 text-white' : 'bg-slate-100 text-slate-500'}`}>{done ? '✓' : n}</div>
      <div><div className="font-medium text-slate-900">{title}</div><div className="mt-0.5 text-slate-500">{children}</div></div>
    </li>
  )
}
