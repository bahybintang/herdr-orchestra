import { useState } from 'react'
import { Button, Segmented, SwitchTwice } from '../parts/controls'
import { Rows, Setting } from '../parts/rows'
import { useAgent } from '../lib/agent'
import { isOpen, plural } from '../lib/alerts'
import { api } from '../lib/api'
import { modeOf, moodOf, planOf, type Mode } from '../lib/mood'
import { HEALTH, partsOf } from '../lib/parts'
import { useNarrow } from '../lib/route'
import { cx } from '../lib/cx'
import { at, between, now } from '../lib/time'
import { tools } from '../lib/tools'
import type { AgentState } from '../lib/types'
import { useAction } from '../lib/use-action'
import { ConnectionRows } from '../pages/connection-rows'

/** What the engineer can do about a problem. The server says only what is wrong. */
const NEXT: Record<string, string> = {
  'notification rules': 'Check your notification rules in the Opsgenie app. The agent keeps trying.', Opsgenie: 'Watch the Opsgenie app until this goes away. The agent keeps trying.',
  PagerDuty: 'Watch the PagerDuty app until this goes away. The agent keeps trying.', 'PagerDuty set-up': 'Look at My Profile, Notification Rules in PagerDuty. The agent tries again every 5 minutes.',
  'Page not delivered': 'The agent sends it again until the phone confirms it. Check the connection of the phone, or turn Tailscale off on it.',
}
const cap = (s: string) => s[0].toUpperCase() + s.slice(1), stop = (s: string) => s.replace(/\.?$/, '.')

const WEEK = 7 * 86400, pad = (n: number) => String(n).padStart(2, '0')
/** The value of a date and time field, in the time of this device. */
const local = (t: number) => { const d = new Date(t * 1000); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}` }
/** The next 08:00. */
const morning = () => { const d = new Date(); d.setHours(8, 0, 0, 0); if (d.getTime() <= Date.now()) d.setDate(d.getDate() + 1); return d.getTime() / 1000 }

function Plan({ state: s, done }: { state: AgentState; done: () => void }) {
  const was = modeOf(s.enabled), [mode, setMode] = useState<Mode>(was), [until, setUntil] = useState(() => local(s.enabled.until ?? morning())), [open, setOpen] = useState(was === 'off' && !s.enabled.until), { busy, run } = useAction()
  const timed = mode === 'on' || mode === 'off' && !open, n = s.active.filter(isOpen).length, t = new Date(until).getTime() / 1000, good = t > now() && t < now() + WEEK, end = timed && good ? t : null
  return <form noValidate className="space-y-3" onSubmit={e => { e.preventDefault(); if (timed && !end) return; void run(() => api('/api/duty', { mode, until: end }), { auto: 'It follows your shifts.', on: `On until ${end && at(end)}.`, off: `Off${end ? ` until ${at(end)}` : ''}.` }[mode]).then(ok => { if (ok) done() }) }}>
    <Segmented name="When it works" className="w-full" value={mode} set={v => setMode(v as Mode)} options={[['auto', 'My shifts'], ['on', 'On'], ['off', 'Off']]} />
    {mode === 'off' && <Segmented name="How long it is off" className="w-full" value={open ? 'open' : 'time'} set={v => setOpen(v === 'open')} options={[['time', 'Until a time'], ['open', 'Until I turn it on']]} />}
    {timed && <div className="space-y-2"><label className="flex items-center gap-3"><span className="flex-1">Until</span><input type="datetime-local" required value={until} min={local(now())} max={local(now() + WEEK)} aria-invalid={!good || undefined} aria-describedby={good ? undefined : 'until-bad'} onChange={e => setUntil(e.target.value)} className={cx('field w-52!', !good && 'border-bad!')} /></label>
      {!good && <p id="until-bad" role="alert" className="text-right text-small text-bad">A time within the next 7 days</p>}
      <div className="flex justify-end gap-2">{[2, 4, 8].map(h => <Button key={h} onClick={() => setUntil(local(now() + h * 3600))}>{h} hours</Button>)}</div></div>}
    <p className="text-small text-muted">{mode === 'auto' ? 'It starts and stops with your primary shift.' : mode === 'on' ? 'It works also when you are not primary, and takes every P1 to P3 alert of the team.' : `${cap(tools.usual)} about every alert.`}{end ? ` It follows your shifts again ${at(end)}.` : ''}</p>
    {mode === 'off' && n > 0 && <p role="alert" className="text-small text-warn">{plural(n, 'alert')} {n === 1 ? 'is' : 'are'} not finished and {n === 1 ? 'goes' : 'go'} back to {tools.who}.</p>}
    <div className="flex justify-end gap-2"><Button kind="bare" onClick={done}>Cancel</Button><Button type="submit" kind="main" busy={busy} off={timed && !end}>Set</Button></div>
  </form>
}

export function State() {
  const { state: s, error, lastContact } = useAgent(), m = moodOf(s, error, lastContact), narrow = useNarrow(), power = useAction(), [plan, setPlan] = useState(false)
  const on = !!s?.enabled.on, n = s?.active.filter(isOpen).length ?? 0, p = partsOf(s), own = (['vpn', 'aws', 'phone'] as const).filter(id => p[id])
  const linked = own.flatMap(id => HEALTH[id] ?? []), ill = Object.entries(s?.health ?? {}).filter(([k]) => !linked.includes(k))
  return <div className="px-3 pt-1"><Rows label="On-call">
    <div role={m.old ? 'alert' : undefined}><Setting tight name={m.name} help={m.help} tone={m.tone}>
      {s && !m.old && <SwitchTwice name="On-call" on={on} busy={power.busy} asks={next => !next} sure={`Click again to turn it off.${n ? ` ${plural(n, 'alert')} ${n === 1 ? 'goes' : 'go'} back to ${tools.who}.` : ''}`}
        set={next => void power.run(() => api('/api/duty', next ? { mode: 'auto' } : { mode: 'off', until: null }), next ? 'It follows your shifts.' : 'On-call is off.')} />}</Setting></div>
    {s && !m.old && <Setting tight name="When it works" open={plan} onClick={() => setPlan(!plan)} below={plan && <Plan state={s} done={() => setPlan(false)} />}><span className="max-w-48 text-right text-small text-muted">{planOf(s)}</span></Setting>}
    {s?.gap && <Setting tight name={`Not watched ${between(s.gap.from, s.gap.to)}`} tone="warn" help={`The laptop slept or the agent was down. Look in ${tools.who} for alerts of that time.`} />}
    {ill.map(([k, why]) => <Setting key={k} tight name={cap(k)} tone="warn" help={[stop(why), NEXT[k]].filter(Boolean).join(' ')} />)}
    {s && <ConnectionRows state={s} tight only={narrow ? 'ill' : undefined} />}
  </Rows></div>
}
