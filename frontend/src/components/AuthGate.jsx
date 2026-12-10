import { useCallback, useEffect, useState } from 'react'
import { Lock, Loader2 } from 'lucide-react'
import { api, backendUrl, defaultBackend, hosted, setBackend } from '../services/api.js'

// Decides whether to show the app: asks the backend if a password is needed and whether this browser is logged in.
export default function AuthGate({ children }) {
  const [state, setState] = useState('loading')   // loading | unreachable | login | ok
  const [error, setError] = useState('')
  const [address, setAddress] = useState(hosted ? backendUrl() : '')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)

  const check = useCallback(async () => {
    setState('loading')
    try {
      const s = await api.authStatus()
      setState(s.authenticated ? 'ok' : 'login')
    } catch { setState('unreachable') }
  }, [])
  useEffect(() => { check() }, [check])
  useEffect(() => { const f = () => check(); window.addEventListener('wa-auth', f); return () => window.removeEventListener('wa-auth', f) }, [check])

  async function submit(e) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      if (hosted) setBackend(address || defaultBackend)
      await api.login(password); setPassword(''); await check()
    } catch (err) { setError(err.message === 'Failed to fetch' ? 'Cannot reach the backend at that address.' : err.message) }
    setBusy(false)
  }

  if (state === 'ok') return children
  if (state === 'loading') return <div className="grid min-h-screen place-items-center text-slate-400"><Loader2 className="animate-spin" /></div>
  return (
    <div className="grid min-h-screen place-items-center bg-slate-50 px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex items-center gap-2 text-lg font-semibold text-slate-900"><Lock size={18} className="text-brand-600" />Sequential Messenger</div>
        {state === 'unreachable' && <p className="mb-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">Cannot reach the backend. Check that it is running and the address is right.</p>}
        {hosted && (
          <label className="mb-3 block text-sm font-medium text-slate-700">Backend address
            <input className="input mt-1" value={address} onChange={(e) => setAddress(e.target.value)} placeholder={defaultBackend} />
            <span className="mt-1 block text-xs font-normal text-slate-500">The computer or server running the messenger, e.g. https://my-pc.tailnet.ts.net or https://messenger.example.com</span>
          </label>
        )}
        <label className="block text-sm font-medium text-slate-700">Password
          <input className="input mt-1" type="password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p className="mt-3 text-sm text-red-600">{error}</p>}
        <button className="btn-primary mt-5 w-full" disabled={busy || (state === 'login' && !password)}>{state === 'unreachable' ? 'Try again' : 'Log in'}</button>
        {state === 'login' && <p className="mt-3 text-xs text-slate-500">Forgot it? On the host computer run <code>./set-password.sh</code>.</p>}
      </form>
    </div>
  )
}
