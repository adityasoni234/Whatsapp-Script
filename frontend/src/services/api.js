// Thin fetch wrapper. The token comes from a <meta> tag injected by the backend (production) or is added by the
// Vite dev proxy (development). It is never stored in localStorage or put in a URL.
const meta = typeof document !== 'undefined' ? document.querySelector('meta[name="wa-token"]') : null
// Served by the backend: same origin + injected token. Hosted elsewhere (e.g. Firebase): the user enters the local
// backend address and token once; they are kept in sessionStorage only (cleared when the tab closes).
let BASE = ''
let TOKEN = meta?.content || ''
export const hosted = !TOKEN && import.meta.env.PROD && !/^(127\.0\.0\.1|localhost)$/.test(location.hostname) ? true : false
try {
  const saved = hosted ? JSON.parse(sessionStorage.getItem('wa-conn') || 'null') : null
  if (saved?.url && saved?.token) { BASE = saved.url.replace(/\/+$/, ''); TOKEN = saved.token }
} catch { /* ignore */ }
export const connected = () => !hosted || !!TOKEN
export function saveConnection(url, token) {
  sessionStorage.setItem('wa-conn', JSON.stringify({ url: url.trim(), token: token.trim() }))
  location.reload()
}
export function clearConnection() { try { sessionStorage.removeItem('wa-conn') } catch { /* ignore */ } location.reload() }

export class ApiError extends Error {
  constructor(message, status, problems) {
    super(message)
    this.status = status
    this.problems = problems || []
  }
}

function headers(extra = {}) {
  return TOKEN ? { 'X-API-Token': TOKEN, ...extra } : extra
}

async function parse(res) {
  if (res.ok) {
    if (res.status === 204) return null
    const ct = res.headers.get('content-type') || ''
    return ct.includes('json') ? res.json() : res
  }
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
          onState?.(true)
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
              if (line) { try { onEvent(JSON.parse(line.slice(6))) } catch { /* ignore malformed */ } }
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
