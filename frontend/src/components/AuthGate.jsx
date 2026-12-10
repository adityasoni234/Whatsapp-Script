import { useCallback, useEffect, useState } from 'react'
import { Link2, Loader2, Lock } from 'lucide-react'
import { api, backendUrl, defaultBackend, discoverBackend, hosted, setBackend, setSession } from '../services/api.js'
import { googleIdToken } from '../services/firebase.js'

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
  const [hasPassword, setHasPassword] = useState(true)

  const check = useCallback(async () => {
    setState('loading')
    try {
      let s
      if (hosted) await discoverBackend()        // always prefer the address published by the running messenger
      try { s = await api.authStatus() } catch (e) {
        if (await discoverBackend()) s = await api.authStatus(); else throw e    // address may have changed: re-read it
      }
      setHasPassword(!!s.has_password)
      if (hosted) setAddress(backendUrl())      // show the address that actually answered (auto-discovered), not a stale default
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
    catch (err) {
      const hints = {
        'auth/operation-not-allowed': 'Google sign-in is not switched on in Firebase yet (Authentication → Sign-in method → Google → Enable).',
        'auth/unauthorized-domain': 'This web address is not an authorized domain in Firebase Authentication.',
        'auth/popup-blocked': 'Your browser blocked the sign-in pop-up. Allow pop-ups for this site and try again.',
      }
      if (err.code === 'auth/popup-closed-by-user' || err.code === 'auth/cancelled-popup-request') setError('')
      else setError(hints[err.code] || (err.message === 'Failed to fetch' ? 'Cannot reach the messenger at that address.' : err.message))
    }
    setBusy(false)
  }
  const doGoogle = () => run(async () => {
    await api.googleLogin(await googleIdToken())
  })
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

        {state === 'login' && !hasPassword && (
          <div>
            <p className="mb-4 text-sm text-slate-600">Sign in with your Google account to use the messenger.</p>
            <button type="button" className="btn-primary w-full" disabled={busy} onClick={doGoogle}>Continue with Google</button>
          </div>
        )}

        {((state === 'login' && hasPassword) || state === 'unreachable') && (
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
        {(['setup', 'unreachable'].includes(state) || (state === 'login' && hasPassword)) && (
          <>
            <div className="my-4 flex items-center gap-3 text-xs text-slate-400"><span className="h-px flex-1 bg-slate-200" />or<span className="h-px flex-1 bg-slate-200" /></div>
            <button type="button" className="btn-secondary w-full" disabled={busy} onClick={doGoogle}>
              <svg width="16" height="16" viewBox="0 0 48 48" aria-hidden="true"><path fill="#EA4335" d="M24 9.5c3.5 0 6.6 1.2 9.1 3.6l6.8-6.8C35.8 2.4 30.3 0 24 0 14.6 0 6.5 5.4 2.6 13.2l7.9 6.1C12.4 13.5 17.7 9.5 24 9.5z" /><path fill="#4285F4" d="M46.5 24.5c0-1.6-.1-3.1-.4-4.5H24v9h12.7c-.6 3-2.3 5.5-4.8 7.2l7.6 5.9c4.5-4.1 7-10.2 7-17.6z" /><path fill="#FBBC05" d="M10.5 28.7c-.5-1.5-.8-3-.8-4.7s.3-3.2.8-4.7l-7.9-6.1C.9 16.4 0 20.1 0 24s.9 7.6 2.6 10.8l7.9-6.1z" /><path fill="#34A853" d="M24 48c6.5 0 11.9-2.1 15.9-5.8l-7.6-5.9c-2.1 1.4-4.9 2.3-8.3 2.3-6.3 0-11.6-4.2-13.5-9.9l-7.9 6.1C6.5 42.6 14.6 48 24 48z" /></svg>
              Continue with Google
            </button>
            {state === 'setup' && <p className="mt-2 text-center text-xs text-slate-500">The first Google account used here becomes the owner. Others are refused.</p>}
          </>
        )}
        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
      </div>
    </div>
  )
}
