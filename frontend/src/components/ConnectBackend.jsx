import { useState } from 'react'
import { saveConnection } from '../services/api.js'

// Shown only when the UI is hosted away from the backend (e.g. Firebase Hosting).
export default function ConnectBackend() {
  const [url, setUrl] = useState('http://127.0.0.1:8000')
  const [token, setToken] = useState('')
  return (
    <div className="mx-auto mt-24 max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <h1 className="text-lg font-semibold text-slate-900">Connect to your local backend</h1>
      <p className="mt-2 text-sm text-slate-600">
        This page is only the interface. The messenger itself must be running on your computer (<code>./start.sh</code>).
        Paste the access token from <code>data/.api_token</code>. It stays in this browser tab only.
      </p>
      <label className="mt-4 block text-sm font-medium text-slate-700">Backend address
        <input className="input mt-1" value={url} onChange={(e) => setUrl(e.target.value)} /></label>
      <label className="mt-3 block text-sm font-medium text-slate-700">Access token
        <input className="input mt-1" type="password" value={token} onChange={(e) => setToken(e.target.value)} /></label>
      <button className="btn-primary mt-5 w-full" disabled={!url || !token} onClick={() => saveConnection(url, token)}>Connect</button>
    </div>
  )
}
