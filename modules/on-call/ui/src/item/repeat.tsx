import { useRef, useState } from 'react'
import { useAgent } from '../lib/agent'
import { customerOf, plural } from '../lib/alerts'
import { api } from '../lib/api'
import { partsOf } from '../lib/parts'
import { back, go, to } from '../lib/route'
import { startSession } from '../lib/session'
import { at, now, since } from '../lib/time'
import type { Mute, Repeat } from '../lib/types'
import { useAction } from '../lib/use-action'
import { Actions, Button, Hours, Twice } from '../parts/controls'
import { Body, Card, Head, Letters, Loading } from '../parts/rows'
import { Position } from './alert'

const STILL = 'A P1, or a higher priority than before, still comes through.'
function Again({ q }: { q: Repeat }) {
  const { state } = useAgent(), { busy, run } = useAction(), numbers = `${q.tinies.length < q.n ? 'latest ' : ''}${q.tinies.map(n => '#' + n).join(', ')}`, [hours, setHours] = useState<number | null>(q.mute_hours), tell = (what: string, said: string, more = {}) => void run(() => api('/api/repeat', { key: q.key, do: what, ...more }), said).then(ok => { if (ok) back() })
  const fix = () => void run(async () => { await startSession({ alert: q.alert, text: `This known on-call bug came ${q.n} times (${numbers}). Fix the cause, up to an open pull request. Do not merge or deploy, and do not touch the alert or the on-call agent.` }); await api('/api/repeat', { key: q.key, do: 'fix' }) }, 'Starting an agent.').then(ok => { if (ok) back() })
  return <Card tone="warn"><section className="space-y-3 p-4"><h3 className="font-semibold">The same known bug came {q.n} times since {since(q.first)}</h3>
    <p>Alerts {numbers}. Investigating them cost ${q.cost.toFixed(2)}.</p>
    <p className="max-w-[72ch] text-muted">{q.can_mute ? `Mute: until it ends, the agent acknowledges it by itself, does not investigate it and does not page you. ${STILL}` : 'It includes a P1, so it cannot be muted.'} The other answers stop this question for {q.rest_days} days.</p>
    {q.can_mute && <Hours value={hours} set={setHours} usual={q.mute_hours} />}
    <Actions>{partsOf(state).agents && <Twice kind="main" off={busy} sure="Click again to start an agent on it" run={fix}>Start an agent to fix it</Twice>}
      {q.can_mute && <Twice off={busy || !hours} sure={`Click again to keep it silent until ${at(now() + (hours ?? 0) * 3600)}`} run={() => tell('mute', 'The bug is muted.', { hours })}>Mute{hours ? ` for ${hours} h` : ''}</Twice>}
      <Twice off={busy} sure={`Click again to stop this question for ${q.rest_days} days`} run={() => tell('leave', 'It does not ask again for now.')}>Leave it</Twice></Actions></section></Card>
}
function Silent({ x }: { x: Mute }) {
  const { busy, run } = useAction()
  return <Card><section className="space-y-3 p-4"><h3 className="font-semibold">Silent until {at(x.until)}</h3><p className="max-w-[72ch]">You muted this bug: the agent acknowledges it by itself, does not investigate it and does not page you. {STILL}</p>
    <p className="text-muted">{x.n ? `${plural(x.n, 'alert')} ${x.n === 1 ? 'was' : 'were'} acknowledged since then and not investigated.` : 'It has not come back since then.'}</p>
    <Actions><Twice off={busy} sure="Click again to investigate it again from now on" run={() => void run(() => api('/api/repeat', { key: x.key, do: 'unmute' }), 'The mute has ended.').then(ok => { if (ok) back() })}>End the mute</Twice></Actions></section></Card>
}

/** A known bug that keeps coming, or one that is muted. */
export function RepeatPage({ id }: { id: string }) {
  const { state } = useAgent(), q = state?.repeats?.find(x => x.key === id), x = state?.mutes?.find(m => m.key === id), kept = useRef(q ?? x); if (q ?? x) kept.current = q ?? x
  const k = kept.current, name = k && customerOf(k.customer)
  return <><Head aside={<Position />}>{name && <Letters name={name} />}<span className="min-w-0 truncate">{name ?? 'The same bug again'}</span></Head>
    <Body>{k && <div className="space-y-3"><h2 className="text-title font-semibold text-balance [overflow-wrap:anywhere]">{k.title}</h2><Button onClick={() => go(to('alert', k.alert))}>Show the latest alert</Button></div>}
      {q ? <Again q={q} /> : x ? <Silent x={x} /> : state ? <div className="space-y-3"><p className="text-muted">This is settled.</p><Button onClick={back}>Back to the list</Button></div> : <Loading what="the bug" />}</Body></>
}
