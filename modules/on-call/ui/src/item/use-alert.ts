import { useCallback, useEffect, useRef, useState } from 'react'
import { useAgent } from '../lib/agent'
import { api, ApiError } from '../lib/api'
import type { AlertFull } from '../lib/types'

/** One alert, read again after every poll of the agent. One request at a time, so an older answer can never replace a newer one. */
export function useAlert(id: string) {
  const [alert, setAlert] = useState<AlertFull | null>(null), [error, setError] = useState<ApiError | null>(null), { lastContact } = useAgent()
  const flying = useRef(false), again = useRef(false), gone = useRef(false)
  const load = useCallback(async () => {
    if (flying.current) { again.current = true; return }
    flying.current = true
    do {
      again.current = false
      try { const a = await api<AlertFull>('/api/alert/' + encodeURIComponent(id)); if (gone.current) break; setAlert(a); setError(null) }
      catch (e) { if (gone.current) break; setError(e instanceof ApiError ? e : new ApiError(String(e))) }
    } while (again.current && !gone.current)
    flying.current = false
  }, [id])
  useEffect(() => { gone.current = false; return () => { gone.current = true } }, [])
  useEffect(() => { void load() }, [load, lastContact])
  return { alert, error, load }
}
