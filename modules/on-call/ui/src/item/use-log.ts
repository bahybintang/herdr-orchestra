import { useCallback, useEffect, useRef, useState } from 'react'
import { now } from '../lib/time'
import type { LogEntry } from '../lib/types'

export type Connection = 'connecting' | 'live' | 'lost' | 'closed'

/** The log of one alert as it grows. `onNews` runs for a fresh verdict or page, which changes the alert itself. */
export function useLog(id: string, on: boolean, onNews: () => void) {
  const [entries, setEntries] = useState<LogEntry[]>([]), [connection, setConnection] = useState<Connection>('connecting'), [attempt, setAttempt] = useState(0)
  const last = useRef(0), news = useRef(onNews)
  useEffect(() => { news.current = onNews })
  useEffect(() => {
    if (!on) return
    let buffer: LogEntry[] = [], timer: ReturnType<typeof setTimeout> | undefined
    // The backlog comes as hundreds of messages at once: one render for all of them.
    const flush = () => { timer = undefined; const b = buffer; buffer = []; setEntries(x => [...x, ...b]) }
    const es = new EventSource('/api/stream/' + encodeURIComponent(id))
    es.onopen = () => setConnection('live')
    es.onerror = () => setConnection(es.readyState === EventSource.CLOSED ? 'closed' : 'lost')
    es.onmessage = m => {
      let e: LogEntry; try { e = JSON.parse(m.data) } catch { return }
      if (e.n <= last.current) return
      last.current = e.n; buffer.push(e); timer ??= setTimeout(flush, 60)
      if ((e.kind === 'verdict' || e.kind === 'page') && now() - e.ts < 30) news.current()
    }
    return () => { es.close(); clearTimeout(timer); if (buffer.length) flush() }
  }, [id, on, attempt])
  const reconnect = useCallback(() => { setConnection('connecting'); setAttempt(x => x + 1) }, [])
  return { entries, connection, reconnect }
}
