import { useCallback, useEffect, useState } from 'react'
import { Link2, Loader2, Lock } from 'lucide-react'
import { api, backendUrl, defaultBackend, hosted, setBackend, setSession } from '../services/api.js'

// Decides whether to show the app. Normally there is nothing to do: on the host computer it just opens. From another
// device the private link (…/?key=…) unlocks it once and is remembered. A password is only asked for if one was set.
export default function AuthGate({ children }) {
  const [state, setState] = useState('loading')   // loading | unreachable | locked | login | ok
  const [error, setError] = useState('')
  const [link, setLink] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

  const check = useCallback(async () => {
    setState('loading')
    try {
      const s = await api.authStatus()
      setState(s.authenticated ? 'ok' : s.password_required ? 'login' : 'locked')
    } catch { setState('unreachable') }
  }, [])
  useEffect(() => { check() }, [check])
  useEffect(() => { const f = () => check(); window.addEventListener('wa-auth', f); return () => window.removeEventListener('wa-auth', f) }, [check])

  async function connectLink(e) {
    e.preventDefault(); setError('')
    try {
      const u = new URL(link.trim())
      setBackend(u.origin)
      const k = u.searchParams.get('key')
      if (k) setSession(k)
      await check()
    } catch { setError('That does not look like a link. Paste the full private link, e.g. https://….trycloudflare.com/?key=…') }
  }
  async function submitPassword(e) {
    e.preventDefault(); setBusy(true); setError('')
    try { await api.login(password); setPassword(''); await check() } catch (err) { setError(err.message) }
    setBusy(false)
  }

  if (state === 'ok') return children
  if (state === 'loading') return <div className="grid min-h-screen place-items-center text-slate-400"><Loader2 className="animate-spin" /></div>
  return (
    <div className="grid min-h-screen place-items-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex items-center gap-2 text-lg font-semibold text-slate-900"><Lock size={18} className="text-brand-600" />Sequential Messenger</div>
        {state === 'login' ? (
          <form onSubmit={submitPassword}>
            <label className="block text-sm font-medium text-slate-700">Password
              <input className="input mt-1" type="password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} /></label>
            <button className="btn-primary mt-4 w-full" disabled={busy || !password}>Log in</button>
          </form>
        ) : (
          <>
            <p className="text-sm text-slate-600">
              {state === 'unreachable' ? 'Cannot reach the messenger. Make sure it is running on its computer.' : 'This page needs your private link.'}
              {' '}On the computer running the messenger, run <code>./tunnel.sh</code> (or open <b>Connect WhatsApp</b> there) and copy the link it shows.
              Open that link on this device once — it is remembered.
            </p>
            {(hosted || state === 'unreachable') && (
              <form onSubmit={connectLink} className="mt-4">
                <label className="block text-sm font-medium text-slate-700"><Link2 size={14} className="mr-1 inline" />Paste the private link
                  <input className="input mt-1" value={link} onChange={(e) => setLink(e.target.value)} placeholder={`${defaultBackend} or https://….trycloudflare.com/?key=…`} /></label>
                <button className="btn-primary mt-3 w-full" disabled={!link}>Connect</button>
              </form>
            )}
            {hosted && state === 'unreachable' && <p className="mt-3 text-xs text-slate-500">Currently trying: {backendUrl()}</p>}
          </>
        )}
        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
      </div>
    </div>
  )
}
