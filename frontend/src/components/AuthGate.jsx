import { useCallback, useEffect, useState } from 'react'
import { Link2, Loader2, Lock } from 'lucide-react'
import { api, backendUrl, defaultBackend, hosted, setBackend, setSession } from '../services/api.js'

const SKIP = 'wa-skip-setup'
const skipped = () => { try { return sessionStorage.getItem(SKIP) === '1' } catch { return false } }

// Shows the app, or whichever screen is needed first: create a login (first time, on the host computer), log in with
// username + password, or — only while no login exists and the page is reached remotely — a private key link.
export default function AuthGate({ children }) {
  const [state, setState] = useState('loading')   // loading | unreachable | setup | login | locked | ok
  const [error, setError] = useState('')
  const [address, setAddress] = useState(hosted ? backendUrl() : '')
  const [link, setLink] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [busy, setBusy] = useState(false)

  const check = useCallback(async () => {
    setState('loading')
    try {
      const s = await api.authStatus()
      if (s.authenticated) setState('ok')
      else if (s.password_required) setState('login')
      else if (s.setup_available) setState(skipped() ? 'ok' : 'setup')
      else setState('locked')
    } catch { setState('unreachable') }
  }, [])
  useEffect(() => { check() }, [check])
  useEffect(() => { const f = () => check(); window.addEventListener('wa-auth', f); return () => window.removeEventListener('wa-auth', f) }, [check])

  async function run(fn) {
    setBusy(true); setError('')
    try { await fn(); setPassword(''); setAgain(''); await check() }
    catch (err) { setError(err.message === 'Failed to fetch' ? 'Cannot reach the messenger at that address.' : err.message) }
    setBusy(false)
  }
  const doLogin = (e) => { e.preventDefault(); run(async () => { if (hosted) setBackend(address || defaultBackend); await api.login(username, password) }) }
  const doSetup = (e) => {
    e.preventDefault()
    if (password !== again) { setError('The two passwords do not match.'); return }
    run(() => api.setup(username, password))
  }
  const doLink = (e) => {
    e.preventDefault()
    run(async () => {
      let u
      try { u = new URL(link.trim()) } catch { throw new Error('That does not look like a link.') }
      setBackend(u.origin); const k = u.searchParams.get('key'); if (k) setSession(k)
    })
  }
  const skip = () => { try { sessionStorage.setItem(SKIP, '1') } catch { /* ignore */ } check() }

  if (state === 'ok') return children
  if (state === 'loading') return <div className="grid min-h-screen place-items-center text-slate-400"><Loader2 className="animate-spin" /></div>

  const addressField = hosted && (
    <label className="mb-3 block text-sm font-medium text-slate-700">Messenger address
      <input className="input mt-1" value={address} onChange={(e) => setAddress(e.target.value)} placeholder={defaultBackend} />
      <span className="mt-1 block text-xs font-normal text-slate-500">e.g. https://….trycloudflare.com — the address <code>./tunnel.sh</code> prints</span>
    </label>
  )
  return (
    <div className="grid min-h-screen place-items-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex items-center gap-2 text-lg font-semibold text-slate-900"><Lock size={18} className="text-brand-600" />Sequential Messenger</div>

        {state === 'setup' && (
          <form onSubmit={doSetup} className="space-y-3">
            <p className="text-sm text-slate-600">Create your login. You will use it to open the messenger from any device, so nobody else can.</p>
            <label className="block text-sm font-medium text-slate-700">Username<input className="input mt-1" autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} /></label>
            <label className="block text-sm font-medium text-slate-700">Password (8+ characters)<input className="input mt-1" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
            <label className="block text-sm font-medium text-slate-700">Repeat password<input className="input mt-1" type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></label>
            <button className="btn-primary w-full" disabled={busy || username.trim().length < 3 || password.length < 8}>Create login</button>
            <button type="button" className="btn-ghost w-full text-slate-500" onClick={skip}>Not now (this computer only)</button>
          </form>
        )}

        {(state === 'login' || state === 'unreachable') && (
          <form onSubmit={doLogin}>
            {state === 'unreachable' && <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">Cannot reach the messenger. Make sure it is running on its computer{hosted ? ' and the address is right' : ''}.</p>}
            {addressField}
            <label className="block text-sm font-medium text-slate-700">Username<input className="input mt-1" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} /></label>
            <label className="mt-3 block text-sm font-medium text-slate-700">Password<input className="input mt-1" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
            <button className="btn-primary mt-4 w-full" disabled={busy || !username || !password}>Log in</button>
            <p className="mt-3 text-xs text-slate-500">Forgot it? On the computer running the messenger run <code>./set-password.sh</code> and restart.</p>
          </form>
        )}

        {state === 'locked' && (
          <form onSubmit={doLink}>
            <p className="text-sm text-slate-600">No login has been created yet. Open the messenger on its own computer and create one, or paste the private link that <code>./tunnel.sh</code> printed.</p>
            <label className="mt-4 block text-sm font-medium text-slate-700"><Link2 size={14} className="mr-1 inline" />Private link
              <input className="input mt-1" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://….trycloudflare.com/?key=…" /></label>
            <button className="btn-primary mt-3 w-full" disabled={!link || busy}>Connect</button>
          </form>
        )}
        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
      </div>
    </div>
  )
}
