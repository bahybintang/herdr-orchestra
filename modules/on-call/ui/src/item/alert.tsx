import { ArrowRightIcon, ChevronDownIcon, ChevronUpIcon, ExternalLinkIcon } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { useAgent } from '../lib/agent'
import { alertTone, cap, customerOf, isMine, isOpen, isWaiting, label, plain } from '../lib/alerts'
import { api } from '../lib/api'
import { useOrder } from '../lib/order'
import { back, go, to, useMain } from '../lib/route'
import { ago, at, hm, hms, span, took, useNow, when } from '../lib/time'
import { tools } from '../lib/tools'
import type { AlertFull, Draft, Joined, LogEntry, Remote } from '../lib/types'
import { useAction } from '../lib/use-action'
import { partsOf } from '../lib/parts'
import { usePoll } from '../lib/use-poll'
import { Started } from '../pages/started'
import { Actions, Button, Out, Twice } from '../parts/controls'
import { Prose } from '../parts/prose'
import { Body, Card, Head, Letters, Loading, Rows, Section, SHIFT, TEXT } from '../parts/rows'
import { Ask, Talk } from './ask'
import { DraftCard } from './draft'
import { Feedback } from './feedback'
import { Fold, Log } from './log'
import { useAlert } from './use-alert'
import { useLog } from './use-log'

/** ‹ 3 of 58 ›: through the list without going back to it. */
export function Position() {
  const all = useOrder(), { hash } = useMain(), i = all.indexOf(hash)
  if (i < 0 || all.length < 2) return null
  return <span className="flex items-center"><span className="pr-1 text-small text-muted max-sm:hidden">{i + 1} of {all.length}</span>
    <Button kind="bare" icon aria-label="Previous" off={!i} onClick={() => go(all[i - 1])}><ChevronUpIcon /></Button><Button kind="bare" icon aria-label="Next" off={i === all.length - 1} onClick={() => go(all[i + 1])}><ChevronDownIcon /></Button></span>
}

const same = (a: string | null, b: string | null) => !!a && !!b && a.trim() === b.trim(), named = (a: Pick<AlertFull, 'refs'>) => a.refs?.map(r => r.name).join(' and ') || tools.who
const Part = ({ title, children }: { title: string; children: ReactNode }) => <section><h3 className="mb-0.5 text-small font-medium text-muted">{title}</h3>{children}</section>

/** Paged, and nobody has answered. */
function Paged({ alert: a, also }: { alert: AlertFull; also: ReactNode }) {
  const reason = plain(a.page_reason) || a.summary
  return <Card tone="bad"><section className="space-y-3 p-4"><h3 className="text-title font-semibold text-bad">{a.page_failed ? 'The page may not have reached your phone' : `Paged you ${ago(a.paged!)}, nobody has answered`}</h3>
    {reason && <Prose text={reason} />}<Have alert={a} /><p className="text-small text-muted">Acknowledges it in {named(a)} and stops the escalation.</p>{also}</section></Card>
}
/** The one answer that matters at night, so it is wide under a thumb. */
function Have({ alert: a, text = 'I have it' }: { alert: Pick<AlertFull, 'id' | 'tiny'>; text?: string }) {
  const { busy, run } = useAction()
  return <Button kind="main" busy={busy} className="max-sm:h-11 max-sm:w-full" onClick={() => void run(() => api('/api/answer', { id: a.id }), `#${a.tiny} is yours. ${tools.who} stop${tools.many ? '' : 's'} notifying you about it.`)}>{text}</Button>
}
function Yours({ alert: a, also }: { alert: AlertFull; also: ReactNode }) {
  const { busy, run } = useAction()
  return <Card tone="warn"><section className="space-y-2 px-4 py-3"><Actions className="space-y-0"><p className="min-w-0 flex-1 basis-52">Yours since {at(a.answered!)}. It stays yours until it closes or you say it is over.</p>
    <Twice busy={busy} sure="Click again to say that it is over. The alert itself is not closed." run={() => void run(() => api('/api/settle', { id: a.id }), `#${a.tiny} is over.`)}>It is over</Twice></Actions>{also}</section></Card>
}
/** Open, but another page of the same customer went first. */
function Held({ alert: a }: { alert: Joined }) {
  const n = a.with ? `#${a.with.tiny}` : 'another alert'
  return <Card tone="warn"><section className="space-y-3 p-4"><h3 className="font-semibold">Open, but it did not page you</h3>
    <p className="max-w-[72ch]">{!a.pages_by ? `It joined the page of ${n}, which does not cover it any more. It pages you now.` : a.with?.answered ? `It joined ${n}, which you have. It pages you at ${at(a.pages_by)} at the latest if it is still open, or earlier if ${n} ends.` : `It joined the page of ${n}. It pages you at ${at(a.pages_by)} at the latest if nobody answers ${n}. Taking ${n} does not take this one.`}</p>
    <div className="flex flex-wrap gap-2"><Have alert={a} text={`I have #${a.tiny}`} />{a.with && <Button onClick={() => go(to('alert', a.with!.id))}>Show {n}</Button>}</div></section></Card>
}

/** While it runs: how long, what happens when the time is up, what it found, and the way to stop it. */
function Running({ alert: a, entries }: { alert: AlertFull; entries: LogEntry[] }) {
  const t = useNow(), { state } = useAgent(), stop = useAction(), min = state?.limits.deadline_minutes?.[a.priority], hard = state?.limits.hard_limit_minutes, from = a.acked ?? a.seen ?? a.created, open = t - from, end = min ? from + min * 60 : null, last = state?.activity[a.id]
  const text = a.paged ? `Paged you after ${took(a.paged - from)}` : a.verdict ? 'The verdict is in, and the agent is finishing' : !end ? 'Investigating' : t > end ? `Past the limit${hard ? `, ends by ${hm(from + hard * 60)}` : ''}` : a.priority === 'P3' ? `Ends as unsure at ${hm(end)}` : `Pages you at ${hm(end)} if it is still unclear`
  const notes = entries.filter(e => e.kind === 'note').slice(-3), timed = !a.paged && !a.verdict && min
  return <Card><section className="space-y-3 p-4">
    <div className="flex flex-wrap justify-between gap-x-4"><p className="font-medium">{text}</p><p className="text-muted">{timed ? `${span(open)} of ${min} min` : `Open for ${took(open < 60 ? open : Math.floor(open / 60) * 60)}`}</p></div>
    {timed && <div role="progressbar" aria-label="Time used before the limit" aria-valuenow={Math.min(100, Math.round(open / min / .6))} className="h-1 overflow-hidden rounded-full bg-selected"><div className={t > end! ? 'h-full bg-warn' : 'h-full bg-accent'} style={{ width: `${Math.min(100, open / min / .6)}%` }} /></div>}
    {!a.verdict && (notes.length ? <Part title="Found so far"><ol className="space-y-1.5">{notes.map(e => <li key={e.n} className="grid grid-cols-[2.75rem_minmax(0,1fr)] gap-x-2"><time className="pt-0.5 text-small text-muted">{hm(e.ts)}</time><Prose text={e.text} /></li>)}</ol></Part> : last && <Part title={`Latest step, ${ago(last.ts)}`}><p className="line-clamp-2 text-muted [overflow-wrap:anywhere]">{plain(last.text)}</p></Part>)}
    {a.tab && <p className="text-small text-muted">It runs in Herdr, in the tab “Alert {a.tiny}”. You can type in it there.</p>}
    {(a.state === 'queued' || a.state === 'investigating') && <Actions><Twice kind="red" busy={stop.busy} sure="Click again to stop it. The alert is yours then, and nobody else works on it." run={() => void stop.run(() => api('/api/kill', { id: a.id }), 'The investigation has stopped. The alert is yours.')}>Stop, I take it over</Twice></Actions>}
  </section></Card>
}

function Facts({ alert: a }: { alert: AlertFull }) {
  const facts = ([['Verdict', label(a), TEXT[alertTone(a)]], ['Confidence', a.confidence && cap(a.confidence)], ['Severity', a.severity && !/^no/i.test(a.severity) && cap(a.severity)], ['Priority', a.priority], ['Arrived', when(a.created)], ['Took', a.finished && a.started && took(a.finished - a.started)], ['Cost', a.cost && `$${a.cost.toFixed(2)}`]] as [string, string | false | null | 0, string?][]).filter(f => f[1])
  return <dl className="flex flex-wrap gap-x-6 gap-y-3">{facts.map(([k, v, c]) => <div key={k}><dt className="text-small text-muted">{k}</dt><dd className={c ?? ''}>{v}</dd></div>)}</dl>
}
function Times({ alert: a }: { alert: AlertFull }) {
  const rows = ([['Arrived', a.created], ['Acknowledged', a.acked], ['Investigation began', a.started], ['Paged you', a.paged], ['Answered', a.answered], ['Handed back', a.released], ['Finished', a.finished], ['Over', a.settled]] as [string, number | null][]).filter((x): x is [string, number] => !!x[1]).sort((x, y) => x[1] - y[1])
  return <dl className="grid w-fit grid-cols-[auto_auto] gap-x-6 gap-y-1">{rows.map(([k, t]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd><time dateTime={new Date(t * 1000).toISOString()}>{when(t) + hms(t).slice(5)}</time></dd></div>)}</dl>
}

/** Agents that were started from this page for this alert. */
function Agents({ id }: { id: string }) {
  const { state } = useAgent(), { data, load } = usePoll<Remote>('/api/remote', 10000, partsOf(state).agents && !!state), mine = data?.agents.filter(x => x.alert === id) ?? []
  return mine.length > 0 && <Section title="Agents on this alert"><Rows>{mine.map(x => <Started key={x.id} x={x} reload={load} here />)}</Rows></Section>
}

const WAITS: Record<string, string> = { back: 'did not confirm the hand-back yet. It is tried again.', join: 'did not confirm that the agent has it, so it may still ring. It is tried again.' }
function Report({ alert: a, entries, first }: { alert: AlertFull; entries: LogEntry[]; first?: number }) {
  const { state } = useAgent(), open = isOpen(a), held = state?.grouped?.find(x => x.id === a.id), others = state?.grouped?.filter(x => x.held_by === a.id) ?? [], reason = plain(a.page_reason)
  // The one that was clicked, then what waits, then what is settled.
  const asks = (d: Draft) => ['waiting', 'failed', 'posting', 'saving'].includes(d.status), rank = (d: Draft) => d.n === first ? 0 : asks(d) ? 1 : 2, drafts = [...a.outbox].sort((x, y) => rank(x) - rank(y) || x.n - y.n), top = drafts.filter(d => rank(d) < 2), done = drafts.filter(d => rank(d) === 2)
  const also = others.length > 0 && <div className="flex flex-wrap items-center gap-2 border-t pt-3 text-warn"><p className="min-w-0 flex-1 basis-52">{others.length} more {others.length === 1 ? 'is' : 'are'} open and did not page you: {others.map(o => `#${o.tiny} (${o.pages_by ? `pages by ${at(o.pages_by)}` : 'pages now'})`).join(', ')}. Taking #{a.tiny} does not take {others.length === 1 ? 'it' : 'them'}.</p><Button onClick={() => go(to('alert', others[0].id))}>Show #{others[0].tiny}</Button></div>
  // The clicked draft stands on top; else the report comes first, because the answer rests on it.
  const card = (d: Draft) => <DraftCard key={d.n} draft={d} keys={d === top[0]} lead={d === top[0] && !isWaiting(a)} />
  return <>
    {isWaiting(a) ? <Paged alert={a} also={also} /> : isMine(a) ? <Yours alert={a} also={also} /> : held && <Held alert={held} />}
    {a.refs?.filter(r => r.waits).map(r => <p key={r.id} className="text-warn">{r.name} {WAITS[r.waits!] ?? 'did not confirm the answer yet and may still ring. It is tried again.'}</p>)}
    {open && <Running alert={a} entries={entries} />}
    {top.filter(d => d.n === first).map(card)}
    <Facts alert={a} />
    {(a.summary || a.recommendation || a.evidence) && <Card><div className="space-y-4 p-4">
      {a.summary && <Part title="What it found"><Prose text={a.summary} /></Part>}
      {a.recommendation && <Part title="Do next"><Prose text={a.recommendation} /></Part>}
      {a.cause && !same(a.cause, a.summary) && <Part title="Cause"><Prose text={a.cause} /></Part>}
      {a.impact && <Part title="Impact"><Prose text={a.impact} /></Part>}
      {a.paged && !isWaiting(a) && reason && !(a.summary && reason.includes(a.summary)) && <Part title="Why it paged you"><Prose text={reason} /></Part>}
      {a.evidence && <Part title="Evidence"><Prose text={a.evidence} /></Part>}
      {a.resource && <Part title="Resource"><p className="font-mono text-small [overflow-wrap:anywhere]">{a.resource}</p></Part>}
    </div></Card>}
    {top.filter(d => d.n !== first).map(card)}
    <Talk entries={entries} />
    {done.map(d => <DraftCard key={d.n} draft={d} />)}
    <Agents id={a.id} />
    {!open && a.verdict && <Feedback alert={a} />}
  </>
}

/** `draft`: the row that was clicked, so that draft stands first. */
export function AlertPage({ id, draft }: { id: string; draft?: number }) {
  const { alert: a, error, load } = useAlert(id), { state, error: lost, lastContact } = useAgent(), missing = !a && error?.message === 'not found', { entries, connection, reconnect } = useLog(id, !missing, load)
  useEffect(() => { if (!lost && connection === 'closed') reconnect() }, [lost])       // the agent is back; once only, a refused log keeps its button
  const title = useRef<HTMLHeadingElement>(null), scroller = useRef<HTMLDivElement>(null), focus = useCallback(() => title.current?.focus({ preventScroll: true }), []); useEffect(focus, [focus])
  const verdict = a && label(a), was = useRef<string | null>(null), [news, setNews] = useState('')
  useEffect(() => { if (a?.verdict && was.current && was.current !== verdict) setNews(`${verdict}. ${a.summary ?? ''}`); was.current = verdict }, [a, verdict])
  const row = a ?? state?.active.find(x => x.id === id) ?? state?.timeline.find(x => x.id === id), other = state?.active.find(x => x.id !== id && isWaiting(x)), name = row && customerOf(row.customer)
  return <>
    <Head aside={<Position />}>{name && <Letters name={name} />}<span className="min-w-0 truncate text-muted">{row ? <><span className="text-fg">{name}</span>, #{row.tiny}, {row.priority}, {ago(row.created)}</> : 'Alert'}</span></Head>
    {other && <a href={to('alert', other.id)} className="flex min-h-10 shrink-0 items-center gap-2 border-b bg-bad/12 px-3 py-2 font-medium text-bad hover:underline lg:px-5"><span className="line-clamp-2 min-w-0 flex-1 [overflow-wrap:anywhere]">Another alert waits for you: #{other.tiny} {other.title}</span><ArrowRightIcon aria-hidden className="size-4 shrink-0" /></a>}
    <p role="status" className="sr-only">{news}</p>
    <div ref={scroller} className="scroll-y min-h-0 flex-1 [overflow-anchor:none]"><div className="mx-auto max-w-[840px] space-y-5 px-3 py-4 lg:px-5">
      {lost && a && <p role="alert" className="text-bad">{lost.auth ? 'Your session has ended. Reload the page and enter the password.' : `No answer from the agent. What you see is from ${hms(lastContact)}.`}</p>}
      <div className="space-y-3"><h2 ref={title} tabIndex={-1} className="text-title font-semibold text-balance [overflow-wrap:anywhere]">{row?.title ?? (missing ? 'This alert is not here' : error ? 'Could not load the alert' : 'Alert')}</h2>
        {a && ((a.refs?.length ?? 0) > 0 || a.lead) && <div className="flex flex-wrap gap-2">{a.refs?.map(r => r.link && /^https:\/\//.test(r.link) ? <Out key={r.id} href={r.link}>Open in {r.name}<ExternalLinkIcon aria-hidden /></Out> : <span key={r.id} className="text-muted">{r.name} #{r.tiny}</span>)}{a.lead && <Button onClick={() => go(to('alert', a.lead!))}>Show the alert it joined</Button>}</div>}</div>
      {a ? <><Report alert={a} entries={entries} first={draft} /><Log entries={entries} connection={connection} reconnect={reconnect} open={isOpen(a)} scroller={scroller} /><Fold line="Times">{() => <Times alert={a} />}</Fold></>
        : missing ? <div className="space-y-3"><p className="text-muted">The link may be old, or the alert came in while the agent was off.</p><Button onClick={back}>Back to the list</Button></div>
          : error ? <div className="space-y-3"><p role="alert">{error.message}</p><Button onClick={() => void load()}>Try again</Button></div> : <Loading what="what the investigation found" />}
    </div></div>
    {a && !isOpen(a) && !isWaiting(a) && <div className="shrink-0 px-3 pt-1 pb-[max(.75rem,env(safe-area-inset-bottom))] lg:px-5"><div className="mx-auto max-w-[800px]"><Ask alert={a} /></div></div>}
  </>
}

/** A draft stands on top of its alert; one without an alert is about the shift. */
export function DraftPage({ n }: { n: number }) {
  const { state } = useAgent(), live = state?.outbox.find(d => d.n === n), kept = useRef(live); if (live) kept.current = live
  const d = kept.current
  if (d?.alert) return <AlertPage key={d.alert} id={d.alert} draft={n} />
  return <><Head aside={<Position />}><Letters name={SHIFT} /><span className="font-medium">{SHIFT}</span></Head><Body>{d ? <DraftCard draft={d} keys lead /> : state ? <div className="space-y-3"><p className="text-muted">This draft does not wait any more.</p><Button onClick={back}>Back to the list</Button></div> : <Loading what="the draft" />}</Body></>
}
