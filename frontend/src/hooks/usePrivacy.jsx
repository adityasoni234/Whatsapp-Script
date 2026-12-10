import { createContext, useContext, useState } from 'react'
import { maskPhone } from '../utils/format.js'

const Ctx = createContext({ mask: false, setMask: () => {}, phone: (p) => p })

export function PrivacyProvider({ children }) {
  const [mask, setMaskState] = useState(() => {
    try { return localStorage.getItem('wa-mask-phones') === '1' } catch { return false }
  })
  const setMask = (v) => { setMaskState(v); try { localStorage.setItem('wa-mask-phones', v ? '1' : '0') } catch { /* ignore */ } }
  return <Ctx.Provider value={{ mask, setMask, phone: (p) => (mask ? maskPhone(p) : p) }}>{children}</Ctx.Provider>
}

export const usePrivacy = () => useContext(Ctx)
