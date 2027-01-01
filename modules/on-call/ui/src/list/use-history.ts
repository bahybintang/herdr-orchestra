import { useCallback, useEffect, useRef, useState } from 'react'
import { useAgent } from '../lib/agent'
import { api } from '../lib/api'
import type { AlertRow } from '../lib/types'

const PAGE = 200
export interface Filters { q: string; customer: string; verdict: string; priority: string }
export const NONE: Filters = { q: '', customer: '', verdict: '', priority: '' }
const keyOf = (f: Filters) => new URLSearchParams(Object.entries(f).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v)).toString()
interface Data { key: string; rows: AlertRow[]; more: boolean; error: string | null }
const fetchRows = (key: string, before?: number) => api<AlertRow[]>('/api/history?' + new URLSearchParams([...new URLSearchParams(key), ...before ? [['before', String(before)]] : []]))
const merge = (a: AlertRow[], b: AlertRow[]) => [...new Map([...a, ...b].map(r => [r.id, r])).values()].sort((x, y) => y.created - x.created)

/** Rows belong to one filter (`key`). A result for another filter is dropped; a refresh and an "older" request of the same filter may overlap. */
export function useHistory(filters: Filters) {
  const key = keyOf(filters), { error: lost } = useAgent()
  const [data, set] = useState<Data | null>(null), [asking, setAsking] = useState(false), wanted = useRef(key), turn = useRef(0)

  const load = useCallback(async (k: string) => {
    const mine = ++turn.current; setAsking(true)
    try {
      const r = await fetchRows(k); if (mine !== turn.current || k !== wanted.current) return
      set(d => {
        const page = r.length === PAGE
        // Nothing in common: a filter change, or more than one page of news. Joining them would hide a gap.
        if (d?.key !== k || d.error || page && !d.rows.some(x => r.some(y => y.id === x.id))) return { key: k, rows: r, more: page, error: null }
        // This page is the whole truth for its time span, so a row that is not in it no longer matches.
        const floor = page ? r[r.length - 1].created : -Infinity, older = d.rows.filter(x => x.created < floor)
        return { key: k, rows: merge(older, r), more: older.length ? d.more : page, error: null }
      })
    } catch (e) {
      if (mine !== turn.current || k !== wanted.current) return
      // A refresh that fails keeps its rows. A new filter that fails has none to show.
      set(d => d?.key === k && !d.error ? d : { key: k, rows: [], more: false, error: (e as Error).message })
    } finally { if (mine === turn.current) setAsking(false) }
  }, [])

  const older = useCallback(async () => {
    const d = data; if (!d?.rows.length) return
    const r = await fetchRows(d.key, d.rows[d.rows.length - 1].created)
    set(x => x?.key === d.key ? { ...x, rows: merge(r, x.rows), more: r.length === PAGE } : x)
  }, [data])

  const first = useRef(true)
  useEffect(() => { wanted.current = key; turn.current++; const t = setTimeout(() => void load(key), first.current ? 0 : 250); first.current = false; return () => clearTimeout(t) }, [key, load])
  const down = useRef(false)
  useEffect(() => { if (down.current && !lost) void load(wanted.current); down.current = !!lost }, [lost, load])
  useEffect(() => { const t = setInterval(() => { if (!down.current && !document.hidden) void load(wanted.current) }, 15000); return () => clearInterval(t) }, [load])

  return { data, filtered: !!key, busy: data?.key !== key || !!data.error && asking, older, retry: () => void load(key) }
}
