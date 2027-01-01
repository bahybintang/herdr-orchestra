import { useCallback, useState, type KeyboardEvent } from 'react'
import { Popover } from 'radix-ui'
import { alertTone, customerOf, isOpen, label, plural } from '../lib/alerts'
import { cx } from '../lib/cx'
import { pages, type Due } from '../lib/due'
import { go, to } from '../lib/route'
import { hm } from '../lib/time'
import type { Priority, TimelineRow } from '../lib/types'
import { Tag } from '../parts/rows'
import { Glyph, glyphOf } from '../parts/verdict'

const LANES: Priority[] = ['P1', 'P2', 'P3'], LANE = 40, HEIGHT = LANES.length * LANE, DAY = 86400, AHEAD = 1800
const INSET = 14, TARGET = 24           // marks nearer than one target would cover each other, so they merge
const RANK = ['real', 'open', 'unsure', 'known', 'recovered', 'noise', 'none']

interface Cluster { lane: number; x: number; rows: TimelineRow[] }
/** What runs now keeps its own mark next to Now, so a finished alert never hides in it. */
function cluster(rows: TimelineRow[], x: (t: number) => number, edge: number): Cluster[] {
  return LANES.flatMap((p, lane) => {
    const out: Cluster[] = [], all = rows.filter(a => a.priority === p).sort((a, b) => a.created - b.created), open = all.filter(isOpen), limit = open.length ? edge - TARGET : edge
    for (const r of all.filter(a => !isOpen(a))) {
      out.push({ lane, x: Math.min(limit, x(r.created)), rows: [r] })
      for (let a = out.at(-2), b = out.at(-1)!; a && b.x - a.x < TARGET; a = out.at(-2), b = out.at(-1)!) {
        const n = a.rows.length, m = b.rows.length
        out.splice(-2, 2, { lane, x: (a.x * n + b.x * m) / (n + m), rows: [...a.rows, ...b.rows] })
      }
    }
    if (open.length) out.push({ lane, x: edge, rows: open })
    return out
  }).sort((a, b) => a.x - b.x || a.lane - b.lane)
}

export function Strip({ rows, due, now }: { rows: TimelineRow[]; due: Due[]; now: number }) {
  const [width, setWidth] = useState(0), [at, setAt] = useState<string | null>(null)
  const measure = useCallback((el: HTMLDivElement) => { const r = new ResizeObserver(([e]) => setWidth(e.contentRect.width)); r.observe(el); return () => r.disconnect() }, [])
  // The half hour ahead has a scale of its own: on the scale of the day it would be 7 px wide on a phone.
  const ahead = Math.min(150, Math.max(76, width * .11)), nowX = width - ahead, start = now - DAY
  const x = (t: number) => INSET + Math.min(1, Math.max(0, (t - start) / DAY)) * (nowX - INSET), later = (t: number) => nowX + Math.min(1, Math.max(0, (t - now) / AHEAD)) * (ahead - INSET)
  const marks = width ? cluster(rows, x, nowX - 20) : [], current = marks.find(m => m.rows.some(r => r.id === at)) ?? marks.at(-1)

  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>('[data-mark]')], i = all.indexOf(e.target as HTMLElement)
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: all.length - 1 }[e.key]
    if (i < 0 || to == null) return
    e.preventDefault(); all[to]?.focus()
  }
  return (
    <div className="flex p-3">
      <div aria-hidden className="w-7 shrink-0 text-small text-muted">{LANES.map(p => <div key={p} className="flex items-center" style={{ height: LANE }}>{p}</div>)}</div>
      <div ref={measure} role="group" aria-label="Alerts of the last 24 hours by priority. Use the left and right arrow keys." onKeyDown={move} className="relative min-w-0 flex-1" style={{ height: HEIGHT + 30 }}>
        <div aria-hidden className="absolute inset-x-0 top-0 rounded-row bg-code" style={{ height: HEIGHT }} />
        {width > 0 && <Axis width={width} nowX={nowX} start={start} now={now} x={x} />}
        {width > 0 && <Fuses width={width} nowX={nowX} due={due} later={later} />}
        {marks.map(m => <Mark key={m.rows[0].id} mark={m} tab={m === current} left={m.x >= nowX - 22} onFocus={() => setAt(m.rows[0].id)} />)}
      </div>
    </div>
  )
}

function Axis({ width, nowX, start, now, x }: { width: number; nowX: number; start: number; now: number; x: (t: number) => number }) {
  const step = width < 600 ? 6 : 3, hours: number[] = [], d = new Date(start * 1000); d.setMinutes(0, 0, 0)
  for (let i = 0; i < 26; i++) { d.setHours(d.getHours() + 1); const t = d.getTime() / 1000; if (d.getHours() % step === 0 && t < now && x(t) > 20 && x(t) < nowX - 2) hours.push(t) }
  return (
    <div aria-hidden className="text-meta text-muted">
      {LANES.slice(1).map((p, i) => <div key={p} className="absolute inset-x-0 border-t" style={{ top: (i + 1) * LANE }} />)}
      <div className="absolute top-0 right-0 rounded-r-row bg-accent/10" style={{ left: nowX, height: HEIGHT }} />
      {hours.map(t => <div key={t}><div className="absolute top-0 border-l" style={{ left: x(t), height: HEIGHT }} />{x(t) < nowX - 42 && <span className="absolute -translate-x-1/2" style={{ left: x(t), top: HEIGHT + 9 }}>{hm(t)}</span>}</div>)}
      <Border nowX={nowX} width={width} start={start} now={now} x={x} />
      <div className="absolute top-0 w-0.5 -translate-x-1/2 bg-accent forced-color-adjust-none" style={{ left: nowX, height: HEIGHT + 8 }} />
      <span className="absolute -translate-x-1/2 font-semibold text-blue" style={{ left: nowX, top: HEIGHT + 9 }}>Now</span>
      <span className="absolute right-0" style={{ top: HEIGHT + 9 }}>+30 min</span>
    </div>
  )
}

/** The graduated border of a chart: one segment per hour up to Now, then one per 5 minutes. It shows that the scale changes there. */
function Border({ nowX, width, start, now, x }: { nowX: number; width: number; start: number; now: number; x: (t: number) => number }) {
  const first = Math.ceil(start / 3600) * 3600, dark: [number, number][] = [], step = (width - nowX) / 6
  for (let t = first; t < now; t += 7200) dark.push([x(t), Math.min(nowX, x(t + 3600))])
  return <svg width={width} height={5} className="absolute left-0 forced-color-adjust-none" style={{ top: HEIGHT }}>
    <rect x=".5" y=".5" width={width - 1} height="4" className="fill-code stroke-line" />
    {dark.map(([a, b]) => <rect key={a} x={a} y="1" width={Math.max(0, b - a)} height="3" className="fill-dim" />)}
    {[0, 2, 4].map(i => <rect key={i} x={nowX + i * step} y="1" width={step} height="3" className="fill-accent" />)}
  </svg>
}

/** One dashed line per running deadline. A full flag pages you, an empty one ends as unsure. The legend says the next one in words. */
function Fuses({ width, nowX, due, later }: { width: number; nowX: number; due: Due[]; later: (t: number) => number }) {
  const used = [0, 0, 0]
  return (
    <svg aria-hidden width={width} height={HEIGHT} className="pointer-events-none absolute top-0 left-0 stroke-blue forced-color-adjust-none">
      {due.map(({ alert: a, at }) => {
        const lane = LANES.indexOf(a.priority), end = later(at), y = (lane + 1) * LANE - 6 - (used[lane]++ % 3) * 11
        return <g key={a.id} strokeWidth={1.5}><path d={`M${nowX} ${y}H${end}`} strokeDasharray="4 3" /><path d={`M${end} ${y}v-9l7 3l-7 3`} strokeLinejoin="round" className={pages(a) ? 'fill-blue' : 'fill-code'} /></g>
      })}
    </svg>
  )
}

const sentence = (a: TimelineRow) => `${hm(a.created)} ${label(a)}${a.paged ? ', paged you' : ''}. ${a.priority} ${customerOf(a.customer)}: ${a.title}`

function Mark({ mark: { lane, x, rows }, tab, left, onFocus }: { mark: Cluster; tab: boolean; left: boolean; onFocus: () => void }) {
  const [open, setOpen] = useState(false), many = rows.length > 1, kind = RANK.find(k => rows.some(r => glyphOf(r) === k)) ?? 'none', paged = rows.filter(r => r.paged).length, first = hm(rows[0].created), last = hm(rows.at(-1)!.created)
  const text = many ? `${plural(rows.length, `${rows[0].priority} alert`)}${first === last ? ` at ${first}` : `, ${first} to ${last}`}${paged ? `, ${paged} paged you` : ''}` : sentence(rows[0])
  const button = <button type="button" data-mark tabIndex={tab ? 0 : -1} aria-label={text} title={text} onFocus={onFocus} onClick={many ? undefined : () => go(to('alert', rows[0].id))}
    className="absolute grid w-6 -translate-x-1/2 place-items-center rounded-row hover:bg-hover focus-visible:-outline-offset-2" style={{ left: x, top: lane * LANE + 1, height: LANE - 1 }}>
    <span className={cx('grid size-6 place-items-center rounded-full', paged > 0 && 'border-2 border-fg')}><Glyph kind={kind} /></span>
    {many && <span aria-hidden className={cx('absolute top-0.5 rounded-tag bg-code px-0.5 text-meta leading-none font-semibold', left ? 'right-[calc(50%+6px)]' : 'left-[calc(50%+8px)]')}>{rows.length}</span>}
  </button>
  if (!many) return button
  return <Popover.Root open={open} onOpenChange={setOpen}><Popover.Trigger asChild>{button}</Popover.Trigger>
    <Popover.Portal><Popover.Content sideOffset={4} collisionPadding={12} aria-label={text} className="menu w-96 max-w-[calc(100vw-1.5rem)]"><p className="px-2 py-1 text-small text-muted">{text}</p>
      <ul className="scroll-y max-h-80">{[...rows].reverse().map(a => <li key={a.id}><a href={to('alert', a.id)} onClick={() => setOpen(false)} className="menu-row flex-col items-start! gap-0.5! py-1.5!">
        <span className="line-clamp-2 [overflow-wrap:anywhere]">{a.title}</span><span className="flex flex-wrap items-center gap-2 text-small text-muted">{hm(a.created)}, {customerOf(a.customer)}{a.paged ? ', paged you' : ''}<Tag tone={alertTone(a)}>{label(a)}</Tag></span></a></li>)}</ul></Popover.Content></Popover.Portal></Popover.Root>
}
