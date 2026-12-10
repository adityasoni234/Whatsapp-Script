import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../services/api.js'

// Single SSE connection shared by the whole app: WhatsApp connection status + live campaign snapshots.
const LiveContext = createContext(null)

export function LiveProvider({ children }) {
  const [whatsapp, setWhatsapp] = useState({ state: 'DISCONNECTED', connected: false, detail: '', account: null })
  const [campaigns, setCampaigns] = useState({}) // id -> latest snapshot
  const [streaming, setStreaming] = useState(false)
  const [polled, setPolled] = useState(false)
  const online = streaming || polled
  const listeners = useRef(new Set())

  useEffect(() => api.stream('/events', (ev) => {
    if (ev.type === 'whatsapp') setWhatsapp(ev.status)
    if (ev.type === 'campaign') setCampaigns((c) => ({ ...c, [ev.campaign.id]: ev.campaign }))
    listeners.current.forEach((fn) => fn(ev))
  }, setStreaming), [])

  // Fallback for networks/tunnels that hold back streaming responses: poll while the live stream is not delivering.
  useEffect(() => {
    if (streaming) { setPolled(false); return undefined }
    let stop = false
    const tick = async () => {
      try {
        const st = await api.get('/whatsapp/status')
        const list = await api.get('/campaigns')
        if (stop) return
        setWhatsapp(st)
        setCampaigns((c) => ({ ...c, ...Object.fromEntries(list.map((x) => [x.id, x])) }))
        list.filter((x) => x.status === 'RUNNING').forEach((x) => listeners.current.forEach((fn) => fn({ type: 'campaign', campaign: x })))
        setPolled(true)
      } catch { if (!stop) setPolled(false) }
    }
    tick()
    const t = setInterval(tick, 3000)
    return () => { stop = true; clearInterval(t) }
  }, [streaming])

  const subscribe = useCallback((fn) => { listeners.current.add(fn); return () => listeners.current.delete(fn) }, [])
  const value = useMemo(() => ({ whatsapp, setWhatsapp, campaigns, online, subscribe }), [whatsapp, campaigns, online, subscribe])
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>
}

export const useLive = () => useContext(LiveContext)

export function useApi(fn, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const reload = useCallback(async () => {
    try { setState((s) => ({ ...s, loading: true })); setState({ data: await fn(), error: null, loading: false }) }
    catch (e) { setState({ data: null, error: e, loading: false }) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { reload() }, [reload])
  return { ...state, reload }
}
