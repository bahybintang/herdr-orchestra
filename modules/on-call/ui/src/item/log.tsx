import { ArrowDownIcon, ChevronRightIcon } from 'lucide-react'
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { useAgent } from '../lib/agent'
import { plural } from '../lib/alerts'
import { cx } from '../lib/cx'
import { hms } from '../lib/time'
import type { LogEntry } from '../lib/types'
import { Code } from '../parts/command'
import { Button, Segmented } from '../parts/controls'
import { Prose } from '../parts/prose'
import { Loading } from '../parts/rows'
import { logItems, withoutCounter, type Call, type LogItem } from './log-items'
import type { Connection } from './use-log'

const PAGE = 400
export function Fold({ line, count, children }: { line: ReactNode; count?: number; children: () => ReactNode }) {
  const [open, set] = useState(false)
  return <div className="min-w-0"><button type="button" aria-expanded={open} onClick={() => set(!open)} className="flex min-h-6 w-full min-w-0 items-center gap-1.5 rounded-tag text-left text-muted hover:text-fg pointer-coarse:min-h-9">
    <ChevronRightIcon aria-hidden className={cx('size-3.5 shrink-0 transition-transform', open && 'rotate-90')} /><span className="min-w-0 flex-1 truncate">{line}</span>{count && <span className="shrink-0 text-meta">{count} times</span>}</button>
    {open && <div className="space-y-2 py-1.5 pl-5">{children()}</div>}</div>
}
const Result = ({ call: c }: { call: Call }) => c.result === undefined ? <p className="text-small text-muted">No result is linked to this command.</p> : c.result.trim() ? <Code>{c.result}</Code> : <p className="text-small text-muted">The result is empty.</p>
function Runs({ calls }: { calls: Call[] }) {
  const shown = calls.slice(-100)
  if (calls.length === 1) return <><Code>{calls[0].text}</Code><Result call={calls[0]} /></>
  return <>{calls.length > shown.length && <p className="text-small text-muted">The last {shown.length} of {calls.length} are shown.</p>}
    <ol className="space-y-2">{shown.map(c => <li key={c.n} className="space-y-1"><p className="font-mono text-small [overflow-wrap:anywhere]"><span className="text-muted">{hms(c.ts)}</span> {c.text}</p>{c.result !== undefined && <Result call={c} />}</li>)}</ol></>
}

const LABEL: Record<string, [string, string]> = { note: ['Note', 'text-blue'], verdict: ['Verdict', 'text-fg'], page: ['Paged you', 'text-bad'] }
function Text({ item: { kind, text, calls } }: { item: LogItem }) {
  if (calls) return <Fold line={<span className="font-mono text-small">{(calls.length > 1 ? withoutCounter(text) : text).replace(/^run_readonly /, '')}</span>} count={calls.length > 1 ? calls.length : undefined}>{() => <Runs calls={calls} />}</Fold>
  if (kind === 'result') return <Fold line={<span className="font-mono text-small">Result: {text.split('\n')[0].slice(0, 160)}</span>}>{() => <Code>{text}</Code>}</Fold>
  const l = LABEL[kind]
  return l ? <div><p className={cx('text-small font-semibold', l[1])}>{l[0]}</p><Prose text={text} /></div> : <Prose text={text.charAt(0).toUpperCase() + text.slice(1)} className="text-muted" />
}
const Row = memo(({ item }: { item: LogItem }) => <li className="grid grid-cols-[3.75rem_minmax(0,1fr)] gap-x-2 py-1">
  <time dateTime={new Date(item.ts * 1000).toISOString()} className={cx('text-small text-muted', item.calls ? 'pt-1 pointer-coarse:pt-2.5' : 'pt-0.5')}>{hms(item.ts)}</time><Text item={item} />
</li>, (a, b) => a.item.n === b.item.n && a.item.calls?.length === b.item.calls?.length && a.item.calls?.at(-1)?.result === b.item.calls?.at(-1)?.result)

function Status({ connection, open, reconnect }: { connection: Connection; open: boolean; reconnect: () => void }) {
  const { error } = useAgent()
  if (error?.auth) return null
  if (connection === 'closed') return <span className="flex items-center gap-2 text-small text-bad">New steps do not show up.<Button onClick={reconnect}>Connect again</Button></span>
  if (connection === 'lost') return <span className="text-small text-warn">Connection lost, trying again</span>
  return connection === 'live' && open ? <span className="flex items-center gap-1.5 text-small text-ok"><span aria-hidden className="size-1.5 rounded-full bg-ok" />Live</span> : null
}

interface Props { entries: LogEntry[]; connection: Connection; open: boolean; reconnect: () => void; scroller: RefObject<HTMLElement | null> }
/** The rows. They follow the end while the reader is there, and otherwise offer a button. */
function Entries({ entries, connection, open, brief, scroller }: Props & { brief: boolean }) {
  const items = useMemo(() => logItems(entries, brief), [entries, brief]), tail = items.at(-1), lastN = tail?.calls?.at(-1)?.n ?? tail?.n ?? 0, total = entries.length
  const [from, setFrom] = useState(0), [fresh, setFresh] = useState(false), atEnd = useRef(false), seen = useRef(0), grown = useRef<number | null>(null)
  const start = Math.max(0, items.findIndex(x => x.n >= from)), shown = start ? items.slice(start) : items
  const measure = useCallback(() => { const s = scroller.current; if (!s) return; atEnd.current = s.scrollHeight - s.scrollTop - s.clientHeight < 60; if (atEnd.current) setFresh(false) }, [scroller])
  const toEnd = useCallback(() => { const s = scroller.current; if (s) s.scrollTop = s.scrollHeight; atEnd.current = true; setFresh(false) }, [scroller])
  useEffect(() => { const s = scroller.current; s?.addEventListener('scroll', measure, { passive: true }); return () => s?.removeEventListener('scroll', measure) }, [scroller, measure])
  useLayoutEffect(() => {
    if (atEnd.current && open) toEnd(); else if (lastN > seen.current && seen.current && open) setFresh(true)
    seen.current = Math.max(seen.current, lastN)
  }, [lastN, total, brief, toEnd, open])
  // Thousands of rows cost nothing while only the newest are in the page. Never cut above someone who is reading there.
  const first = useRef(true)
  useEffect(() => { if ((atEnd.current || first.current) && shown.length > PAGE * 2) setFrom(items[items.length - PAGE].n); if (items.length) first.current = false }, [items, shown.length])
  useLayoutEffect(() => { const s = scroller.current; if (s && grown.current !== null) { s.scrollTop += s.scrollHeight - grown.current; grown.current = null } }, [from, scroller])
  const earlier = () => { grown.current = scroller.current?.scrollHeight ?? null; atEnd.current = false; setFrom(items[Math.max(0, start - PAGE)].n) }
  return <>
    {start > 0 && <Button className="my-2" onClick={earlier}>Show {Math.min(PAGE, start)} earlier steps</Button>}
    {!items.length && (connection === 'connecting' ? <Loading what="the steps" /> : <p className="py-2 text-muted">{connection !== 'live' ? 'Could not load the steps.' : entries.length ? 'No key points yet. “Every step” shows each command.' : open ? 'Nothing yet. Its commands and notes show up here.' : 'The agent wrote nothing about this alert.'}</p>)}
    {/* An opened row can push the end away without a scroll. */}
    <ol onClick={() => requestAnimationFrame(measure)}>{shown.map(x => <Row key={x.n} item={x} />)}</ol>
    {fresh && <div className="pointer-events-none sticky bottom-3 flex justify-center"><Button className="pointer-events-auto shadow-lg" onClick={toEnd}><ArrowDownIcon />New steps</Button></div>}
  </>
}

/** Every step of the investigation, oldest first. Open while it runs, else one line. The key points of a run are in its card already, so then it starts with every step. */
export function Log(p: Props) {
  const [brief, setBrief] = useState(!p.open), [show, setShow] = useState<boolean | null>(null), open = show ?? p.open
  return <section>
    <div className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-2"><button type="button" aria-expanded={open} onClick={() => setShow(!open)} className="flex min-h-8 items-center gap-1.5 rounded-tag"><ChevronRightIcon aria-hidden className={cx('size-4 text-muted transition-transform', open && 'rotate-90')} /><h3 className="font-semibold">Investigation</h3><span className="text-small text-muted">{p.entries.length ? plural(p.entries.length, 'step') : ''}</span></button>
      <Status {...p} />{open && <Segmented name="What it shows" className="ml-auto" value={brief ? 'brief' : 'all'} set={v => setBrief(v === 'brief')} options={[['brief', 'Key points'], ['all', 'Every step']]} />}</div>
    {open && <div className="pt-1"><Entries {...p} brief={brief} /></div>}
  </section>
}
