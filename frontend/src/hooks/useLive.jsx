import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../services/api.js'

// Single SSE connection shared by the whole app: WhatsApp connection status + live campaign snapshots.
const LiveContext = createContext(null)

export function LiveProvider({ children }) {
  const [whatsapp, setWhatsapp] = useState({ state: 'DISCONNECTED', connected: false, detail: '', account: null })
  const [campaigns, setCampaigns] = useState({}) // id -> latest snapshot
  const [online, setOnline] = useState(false)
  const listeners = useRef(new Set())

  useEffect(() => api.stream('/events', (ev) => {
    if (ev.type === 'whatsapp') setWhatsapp(ev.status)
    if (ev.type === 'campaign') setCampaigns((c) => ({ ...c, [ev.campaign.id]: ev.campaign }))
    listeners.current.forEach((fn) => fn(ev))
  }, setOnline), [])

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
