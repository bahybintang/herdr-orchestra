import { plain } from '../lib/alerts'
import type { LogEntry } from '../lib/types'

export interface Call { n: number; ts: number; text: string; result?: string }
/** One line of the log. `calls` holds the commands of a tool line: more than one when the same command ran again and again. */
export interface LogItem { n: number; ts: number; kind: string; text: string; calls?: Call[] }

const DETAILS = ['tool', 'result', 'say']
/** "(check 7)", "#7" or "attempt 7" at the end. A bare number may be an argument, so it is not a counter. */
export const withoutCounter = (t: string) => t.replace(/\s+(?:\([a-z ]*\d+\)|#\d+|(?:check|attempt|try|poll) \d+)$/i, '')

export function logItems(entries: LogEntry[], brief: boolean): LogItem[] {
  const items: LogItem[] = []; let batch: Call[] = [], closed = false
  for (const e of entries) {
    const text = plain(e.text)
    if (e.kind === 'result') {
      // A result carries no link to its command. Pair them only when a single command was waiting, never by guessing.
      const one = batch.length === 1 && !closed ? batch[0] : null; closed = true
      if (text === 'logged') continue
      if (one) { one.result = text; continue }
    } else if (e.kind === 'tool' && closed) { batch = []; closed = false }
    const item: LogItem = { n: e.n, ts: e.ts, kind: e.kind, text }
    if (e.kind === 'tool') { const call: Call = { n: e.n, ts: e.ts, text }; item.calls = [call]; batch.push(call) }
    if (brief && DETAILS.includes(e.kind)) continue
    const before = items.at(-1)
    if (item.calls && before?.calls && withoutCounter(before.text) === withoutCounter(text)) before.calls.push(...item.calls)
    else items.push(item)
  }
  return items
}
