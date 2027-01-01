import { createContext, use, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { api, ApiError } from './api'
import { setSkew } from './time'
import { readTools } from './tools'
import type { AgentState } from './types'

interface Agent { state: AgentState | null; error: ApiError | null; lastContact: number; refresh: () => Promise<void> }
const Context = createContext<Agent>(null!)
export const useAgent = () => use(Context)

/** Polls the agent every 2.5 s. One failed poll is not worth a word; after two, `error` is set and the last state stays on screen. */
export function AgentProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AgentState | null>(null), [error, setError] = useState<ApiError | null>(null), [lastContact, setLast] = useState(0)
  const flight = useRef<Promise<void> | null>(null), misses = useRef(0), had = useRef(false)
  const poll = useCallback(() => flight.current ??= (async () => {
    try {
      const s = await api<AgentState>('/api/state')
      readTools(s)
      setSkew(s.now); misses.current = 0; had.current = true; setState(s); setLast(s.now); setError(null)
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError(String(e))
      misses.current += err.lost ? 1 : 2
      if (misses.current > 1 || !had.current) setError(err)
    } finally { flight.current = null }
  })(), [])
  // A poll that began before an action knows nothing of it, so wait for that one and then ask again.
  const refresh = useCallback(async () => { await flight.current; await poll() }, [poll])
  useEffect(() => {
    void poll()
    const t = setInterval(poll, 2500), seen = () => { if (!document.hidden) void poll() }
    document.addEventListener('visibilitychange', seen)
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', seen) }
  }, [poll])
  return <Context value={{ state, error, lastContact, refresh }}>{children}</Context>
}
