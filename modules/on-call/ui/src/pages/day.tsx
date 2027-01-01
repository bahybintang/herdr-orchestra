import { FlagIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useAgent } from '../lib/agent'
import { isOpen, plural, VERDICTS } from '../lib/alerts'
import { dues, pages } from '../lib/due'
import { cx } from '../lib/cx'
import { showVerdict } from '../lib/order'
import { back, useNarrow } from '../lib/route'
import { hm, when } from '../lib/time'
import type { AgentState, Verdict } from '../lib/types'
import { Button } from '../parts/controls'
import { Body, Card, Head, Loading, Rows, Section, Setting } from '../parts/rows'
import { Glyph, glyphOf } from '../parts/verdict'
import { Strip } from './strip'

const times = (n: number) => n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`

const KEY = 'oncall-last-visit', AWAY = 4 * 3600
/** Kept outside the page, because it is measured when the page opens and shown when the day is. */
export function useAway(s: AgentState | null) {
  const [gap, setGap] = useState<{ from: number; to: number } | null>(null)
  useEffect(() => {
    if (!s || document.hidden) return          // a tab in the background is not a visit
    try { const last = Number(localStorage.getItem(KEY)); localStorage.setItem(KEY, String(s.now)); if (last && s.now - last > AWAY) setGap({ from: last, to: s.now }) } catch { /* no storage: no note */ }
  }, [s?.now])
  return { gap, seen: () => setGap(null) }
}
function Away({ state: s, gap, seen }: { state: AgentState; gap: { from: number; to: number }; seen: () => void }) {
  const inside = (t: number | null) => !!t && t > gap.from && t <= gap.to, all = s.timeline.filter(a => inside(a.created)), real = all.filter(a => a.verdict === 'real').length, paged = s.timeline.filter(a => inside(a.paged)).length, d = s.outbox.length
  return <Rows><Setting name={gap.to - gap.from > 86400 ? 'In the last 24 hours' : `While you were away, since ${when(gap.from)}`} help={`${all.length ? `${plural(all.length, 'alert')}, ${real || 'none'} real` : 'No alerts'}, ${paged ? `you were paged ${times(paged)}` : 'you were not paged'}.${d ? ` ${plural(d, 'decision')} ${d === 1 ? 'waits' : 'wait'}.` : ''}`}><Button onClick={seen}>Seen</Button></Setting></Rows>
}

/** What stands beside the list when nothing is chosen, and a page of its own on a phone. */
export function DayPage({ away, close }: { away: ReturnType<typeof useAway>; close: boolean }) {
  const { state: s } = useAgent(), narrow = useNarrow()
  if (!s) return <><Head close={close}><h1 className="font-medium">Last 24 hours</h1></Head><Body><Loading what="the last 24 hours" /></Body></>
  const rows = s.timeline, paged = rows.filter(a => a.paged).length, due = s.enabled.on ? dues(s) : [], next = due.find(d => pages(d.alert)), quiet = due.filter(d => !pages(d.alert)), real = rows.filter(a => a.verdict === 'real').length
  const verdicts = (Object.keys(VERDICTS) as Verdict[]).map(v => ({ v, n: rows.filter(a => a.verdict === v).length })).filter(x => x.n), open = rows.filter(a => !a.verdict && isOpen(a)).length, other = rows.filter(a => !a.verdict && !isOpen(a)).length
  const count = (key: string, kind: string, name: string, n: number, click?: () => void) => { const inner = <><span className="flex items-center gap-2 text-small text-muted"><span className="grid w-3.5 place-items-center"><Glyph kind={kind} /></span>{name}</span><span className="text-number font-medium">{n}</span></>, box = 'flex flex-1 basis-27 flex-col gap-1 bg-surface px-4 py-3 text-left'; return click ? <button key={key} type="button" title="Show these in the list" onClick={click} className={cx(box, 'hover:bg-[color-mix(in_srgb,var(--surface)_94%,var(--fg))] focus-visible:-outline-offset-2')}>{inner}</button> : <div key={key} className={box}>{inner}</div> }
  return <><Head close={close}><h1 className="font-medium">Last 24 hours</h1></Head><Body>
    {away.gap && <Away state={s} gap={away.gap} seen={away.seen} />}
    <p className="text-title font-semibold text-balance">{rows.length ? `${plural(rows.length, 'alert')}, ${real || 'none'} real. ${paged ? `You were paged ${times(paged)}.` : 'You were not paged.'}` : 'No alerts in the last 24 hours.'}</p>
    <Section title="When they came"><Card><Strip rows={rows} due={due} now={s.now} />
      {due.length > 0 && <div className="space-y-1 border-t px-4 py-3">{next && <p className="flex gap-2"><FlagIcon aria-hidden className="mt-0.5 size-4 shrink-0 fill-blue text-blue" />#{next.alert.tiny} pages you at {hm(next.at)} if it is still unclear.</p>}{quiet.length > 0 && <p className="flex gap-2"><FlagIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-blue" />{quiet.length === 1 ? `#${quiet[0].alert.tiny} ends as unsure at ${hm(quiet[0].at)}.` : `${quiet.length} end as unsure, the next at ${hm(quiet[0].at)}.`}</p>}</div>}</Card></Section>
    {rows.length > 0 && <Section title="What they were"><div className="flex flex-wrap gap-px overflow-hidden rounded-card border bg-line">
      {verdicts.map(({ v, n }) => count(v, glyphOf({ verdict: v, state: 'done', lead: null }), VERDICTS[v], n, () => { showVerdict(v); if (narrow) back() }))}{open > 0 && count('open', 'open', 'Open now', open)}{other > 0 && count('none', 'none', 'No verdict', other)}</div></Section>}
  </Body></>
}
