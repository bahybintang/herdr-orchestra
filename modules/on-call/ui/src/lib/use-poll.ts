import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

/** Reads one address now and every `ms` while the page is visible. A read that fails keeps the last answer. */
export function usePoll<T>(path: string, ms: number, on = true) {
  const [data, set] = useState<T | null>(null), [error, setError] = useState(''), flying = useRef(false)
  const load = useCallback(async () => {
    if (flying.current) return
    flying.current = true
    try { set(await api<T>(path)); setError('') } catch (e) { setError((e as Error).message) } finally { flying.current = false }
  }, [path])
  useEffect(() => { if (!on) return; void load(); const t = setInterval(() => { if (!document.hidden) void load() }, ms); return () => clearInterval(t) }, [load, ms, on])
  return { data, error, load }
}
