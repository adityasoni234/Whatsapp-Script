// Thin fetch wrapper. The token comes from a <meta> tag injected by the backend (production) or is added by the
// Vite dev proxy (development). It is never stored in localStorage or put in a URL.
const meta = typeof document !== 'undefined' ? document.querySelector('meta[name="wa-token"]') : null
const TOKEN = meta?.content || ''   // present only when the backend serves this page without a password (this computer)

// Where the backend is. Served by the backend itself: same origin. Hosted elsewhere (Firebase etc.): the address the
// user entered at login (any PC, phone or cloud server), kept in localStorage. Login session: a signed token, also local.
export const hosted = typeof location !== 'undefined' && import.meta.env.PROD && !document.querySelector('meta[name="wa-served"]')
const store = {
  get: (k) => { try { return localStorage.getItem(k) || '' } catch { return '' } },
  set: (k, v) => { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k) } catch { /* private mode */ } },
}
export const defaultBackend = 'https://localhost:8443'
// Opening the private link (…/?key=SECRET) remembers the key in this browser and removes it from the address bar.
try {
  const u = new URL(location.href)
  const k = u.searchParams.get('key')
  if (k) { store.set('wa-session', k); u.searchParams.delete('key'); history.replaceState(null, '', u.pathname + u.search + u.hash) }
} catch { /* ignore */ }
let BASE = hosted ? (store.get('wa-backend') || defaultBackend) : ''
let SESSION = store.get('wa-session')
export const backendUrl = () => BASE || location.origin
export function setBackend(url) { BASE = url.trim().replace(/\/+$/, ''); store.set('wa-backend', BASE) }
// Hosted on Firebase: ./tunnel.sh publishes the messenger's current address in /backend.json so nothing has to be typed.
export async function discoverBackend() {
  if (!hosted) return false
  try {
    const j = await fetch('/backend.json', { cache: 'no-store' }).then((r) => r.json())
    if (j?.url && j.url.replace(/\/+$/, '') !== BASE) { setBackend(j.url); return true }
  } catch { /* none published */ }
  return false
}
export const hasSession = () => !!SESSION
export function setSession(t) { SESSION = t || ''; store.set('wa-session', SESSION) }

export class ApiError extends Error {
  constructor(message, status, problems) {
    super(message)
    this.status = status
    this.problems = problems || []
  }
}

function headers(extra = {}) {
  const h = { ...extra }
  if (TOKEN) h['X-API-Token'] = TOKEN
  if (SESSION) h.Authorization = `Bearer ${SESSION}`
  return h
}

async function parse(res) {
  if (res.ok) {
    if (res.status === 204) return null
    const ct = res.headers.get('content-type') || ''
    return ct.includes('json') ? res.json() : res
  }
  if (res.status === 401 && SESSION) { setSession(''); window.dispatchEvent(new Event('wa-auth')) }  // session expired
  let detail = res.statusText
  let problems = []
  try {
    const body = await res.json()
    if (typeof body.detail === 'string') detail = body.detail
    else if (body.detail?.problems) { problems = body.detail.problems; detail = problems.join('; ') }
    else if (Array.isArray(body.detail)) detail = body.detail.map((d) => d.msg).join('; ')
  } catch { /* non-JSON error */ }
  throw new ApiError(detail, res.status, problems)
}

export const api = {
  async authStatus() {   // public route: does not need a session
    const res = await fetch(`${BASE}/api/auth/status`, { headers: headers() })
    return parse(res)
  },
  async login(username, password) {
    const r = await fetch(`${BASE}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) }).then(parse)
    setSession(r.token)
    return r
  },
  async googleLogin(idToken) {
    const r = await fetch(`${BASE}/api/auth/google`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id_token: idToken }) }).then(parse)
    setSession(r.token)
    store.set('wa-email', r.email || '')
    return r
  },
  async setup(username, password) {   // first-time: create the login (only accepted from the computer running the app)
    const r = await fetch(`${BASE}/api/auth/setup`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) }).then(parse)
    setSession(r.token)
    return r
  },
  logout() { setSession(''); store.set('wa-email', ''); window.dispatchEvent(new Event('wa-auth')) },
  get: (path) => fetch(`${BASE}/api${path}`, { headers: headers() }).then(parse),
  post: (path, body) => fetch(`${BASE}/api${path}`, {
    method: 'POST', headers: headers({ 'Content-Type': 'application/json' }), body: JSON.stringify(body ?? {}),
  }).then(parse),
  put: (path, body) => fetch(`${BASE}/api${path}`, {
    method: 'PUT', headers: headers({ 'Content-Type': 'application/json' }), body: JSON.stringify(body ?? {}),
  }).then(parse),
  patch: (path, body) => fetch(`${BASE}/api${path}`, {
    method: 'PATCH', headers: headers({ 'Content-Type': 'application/json' }), body: JSON.stringify(body ?? {}),
  }).then(parse),
  del: (path) => fetch(`${BASE}/api${path}`, { method: 'DELETE', headers: headers() }).then(parse),
  upload: (path, form) => fetch(`${BASE}/api${path}`, { method: 'POST', headers: headers(), body: form }).then(parse),
  // Authenticated file download (can't use <a href> because the token is a header).
  async download(path, filename) {
    const res = await fetch(`${BASE}/api${path}`, { headers: headers() })
    if (!res.ok) await parse(res)
    const url = URL.createObjectURL(await res.blob())
    const a = Object.assign(document.createElement('a'), { href: url, download: filename })
    document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  },
  // Authenticated image fetch → object URL for <img src>.
  async blobUrl(path) {
    const res = await fetch(`${BASE}/api${path}`, { headers: headers() })
    if (!res.ok) return null
    return URL.createObjectURL(await res.blob())
  },
  // Server-sent events over fetch so the token can be sent as a header.
  stream(path, onEvent, onState) {
    const ctrl = new AbortController()
    let stopped = false
    const loop = async () => {
      while (!stopped) {
        try {
          const res = await fetch(`${BASE}/api${path}`, { headers: headers(), signal: ctrl.signal })
          if (!res.ok || !res.body) throw new Error('stream failed')
          const reader = res.body.getReader()
          const dec = new TextDecoder()
          let buf = ''
          for (;;) {
            const { done, value } = await reader.read()
            if (done) break
            buf += dec.decode(value, { stream: true })
            let i
            while ((i = buf.indexOf('\n\n')) >= 0) {
              const chunk = buf.slice(0, i); buf = buf.slice(i + 2)
              const line = chunk.split('\n').find((l) => l.startsWith('data: '))
              if (line) { try { const ev = JSON.parse(line.slice(6)); onState?.(true); onEvent(ev) } catch { /* ignore malformed */ } }
            }
          }
        } catch { /* fall through to retry */ }
        onState?.(false)
        if (!stopped) await new Promise((r) => setTimeout(r, 2000))
      }
    }
    loop()
    return () => { stopped = true; ctrl.abort() }
  },
}
