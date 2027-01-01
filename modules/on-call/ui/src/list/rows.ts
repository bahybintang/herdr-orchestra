import { cap, customerOf, isMine, isOpen, isWaiting, label, plain, alertTone } from '../lib/alerts'
import { standing } from '../lib/answers'
import { flat, lineOf } from '../lib/drafts'
import { to } from '../lib/route'
import { at, day, since } from '../lib/time'
import { SHIFT } from '../parts/rows'
import type { AgentState, AlertRow, TimelineRow, Tone } from '../lib/types'

/** One line of the list. `more`: the same alert again and again, folded into this one. */
export interface Row { key: string; href: string; name: string; title: string; sub: string; ts: number; tag?: string; tone?: Tone; loud?: boolean; more?: Row[] }
export interface Group { name: string; rows: Row[]; past?: boolean }

const two = (a: Partial<AlertRow>) => (a.refs?.length ?? 0) > 1 ? `, ${a.refs!.map(r => r.name).join(' and ')}` : ''
const rowOf = (a: TimelineRow & Partial<AlertRow>, more: Partial<Row> = {}): Row => ({ key: a.id, href: to('alert', a.id), name: customerOf(a.customer), title: a.title, sub: `#${a.tiny}, ${a.priority}${two(a)}${a.paged ? ', paged you' : ''}`, ts: a.created, tag: label(a), tone: alertTone(a), loud: a.verdict === 'real' || a.verdict === 'unsure' || !!a.paged, ...more })

/** "You are needed" stands above the state of the agent, the rest below it. */
export function nowRows(s: AgentState): { needed: Group[]; rest: Group[]; shown: Set<string> } {
  const calls = s.active.filter(isWaiting), mine = s.active.filter(isMine), joined = s.grouped ?? [], same = (id: string) => { const n = s.timeline.filter(a => a.lead === id).length; return n ? `, ${n} of the same` : '' }
  const runs = s.active.filter(a => isOpen(a) && !a.lead && !calls.includes(a) && !mine.includes(a) && !joined.some(j => j.id === a.id))
  const asks = (s.follows ?? []).filter(a => !isOpen(a) && !calls.some(x => x.id === a.id))
  const drafts = s.outbox.filter(d => ['open', 'busy'].includes(standing(d, s.now)))
  const group = (name: string, rows: Row[]): Group[] => rows.length ? [{ name, rows }] : []
  return {
    needed: group('You are needed', calls.map(a => rowOf(a, { title: flat(plain(a.page_reason) || a.summary || a.title), sub: `#${a.tiny}, ${a.priority}${two(a)}${same(a.id)}`, tag: a.page_failed ? 'Page failed' : 'Paged you', tone: 'bad' }))),
    rest: [
      ...group('Yours', mine.map(a => rowOf(a, { tag: 'Yours', tone: 'warn', sub: `#${a.tiny}, ${a.priority}${two(a)}${same(a.id)}` }))),
      ...group('Open too, did not page you', joined.map(a => rowOf(a, { tag: 'Joined', tone: 'warn', sub: `#${a.tiny}, ${a.pages_by ? `pages by ${at(a.pages_by)}` : 'pages now'}, ${a.priority}, with #${a.with?.tiny ?? '?'}` }))),
      ...group('Your decision', drafts.map(d => ({ key: 'd' + d.n, href: to('draft', String(d.n)), name: d.customer ? cap(d.customer) : SHIFT, title: lineOf(d), sub: d.tiny ? `#${d.tiny}` : '', ts: d.ts, loud: true, ...(d.status === 'failed' ? { tag: 'Did not work', tone: 'bad' as const } : d.changes ? { tag: 'Changes production', tone: 'bad' as const } : {}) }))),
      ...group('The same bug again', (s.repeats ?? []).map(q => ({ key: 'q' + q.key, href: to('repeat', q.key), name: customerOf(q.customer), title: q.title, sub: `#${q.tinies.at(-1)}, ${q.priority}, since ${since(q.first)}`, ts: q.last, loud: true, tag: `${q.n} times`, tone: 'warn' as const }))),
      ...group('Was this page right?', (s.opinions ?? []).map(a => rowOf({ ...a, lead: null }, { key: 'o' + a.id, title: flat(a.summary || a.title), ts: a.paged ?? a.created, tag: 'Your opinion', tone: 'muted' }))),
      ...group('Running now', [...runs.map(a => rowOf(a, { sub: `#${a.tiny}, ${a.priority}${two(a)}${same(a.id)}`, loud: true })), ...asks.map(a => rowOf(a, { key: 'f' + a.id, sub: `#${a.tiny}, ${a.priority}`, ts: a.follow!, tag: 'Your question', tone: 'blue', loud: true }))]),
      ...group('Muted by you', (s.mutes ?? []).map(x => ({ key: 'm' + x.key, href: to('repeat', x.key), name: customerOf(x.customer), title: x.title, sub: `Silent until ${at(x.until)}`, ts: x.at, tag: 'Muted', tone: 'muted' as const }))),
    ],
    shown: new Set([...calls, ...mine, ...runs, ...joined].map(a => a.id)),
  }
}

/** The same alert again. A page or another verdict never hides inside a line. */
const again = (a: TimelineRow, b: TimelineRow) => a.title === b.title && a.customer === b.customer && label(a) === label(b) && !a.paged && !b.paged && !isOpen(a) && !isOpen(b)
/** What is over, by day, newest first. `from` starts the first group: the last 24 hours. */
export function pastRows(rows: (TimelineRow & Partial<AlertRow>)[], from: number | null): Group[] {
  const out: (Group & { last: TimelineRow[] })[] = []
  for (const a of rows) {
    const name = from && a.created >= from ? 'Last 24 hours' : day(a.created); let g = out.at(-1)
    // The year is not in the name, so a day one year earlier needs the second test.
    if (g?.name !== name || g.rows.at(-1)!.ts - a.created > 172800) out.push(g = { name, rows: [], past: true, last: [] })
    if (g.last.length && again(g.last[0], a)) { const lead = g.rows.at(-1)!; (lead.more ??= []).push(rowOf(a)); g.last.push(a) } else { g.rows.push(rowOf(a)); g.last = [a] }
  }
  return out
}
