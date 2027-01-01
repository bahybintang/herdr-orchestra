import type { AlertRow, TimelineRow, Tone, Verdict } from './types'

export const VERDICTS: Record<Verdict, string> = { real: 'Real', unsure: 'Unsure', known: 'Known', noise: 'Noise', recovered: 'Recovered', 'taken over': 'Taken over' }
const STATES = { queued: 'Waiting for a slot', investigating: 'Investigating', releasing: 'Handing back', released: 'Handed back', taken: 'Taken by a person', closed: 'Closed', done: 'Finished' }
export const words = (s: string | null | undefined) => { const t = String(s || 'other').replace(/_/g, ' '); return t[0].toUpperCase() + t.slice(1) }
export const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`

export const isOpen = (a: Pick<AlertRow, 'state'>) => ['queued', 'investigating', 'releasing'].includes(a.state)
/** Handed back is over for the page, unless it was handed back because the page did not go through. */
const held = (a: AlertRow) => !a.released || !!a.page_failed
/** Paged and nobody answered: the alarm. */
export const isWaiting = (a: AlertRow) => !!a.paged && !a.answered && !a.settled && held(a)
/** Paged and answered, and not over yet. It stays the engineer's until the alert closes or they say it is over. */
export const isMine = (a: AlertRow) => !!a.paged && !!a.answered && !a.settled && held(a)
export const label = (a: Pick<TimelineRow, 'verdict' | 'state' | 'lead'>) => a.verdict ? VERDICTS[a.verdict] ?? words(a.verdict) : a.lead && isOpen(a) ? 'Joined' : STATES[a.state] ?? words(a.state)

export const cap = (s: string) => s ? s[0].toUpperCase() + s.slice(1) : s
export const customerOf = (c: string | null | undefined) => c && c !== 'unknown' ? cap(c) : 'Unknown customer'
/** The tone of a verdict, or of a state while there is none. */
export const alertTone = (a: Pick<TimelineRow, 'verdict' | 'state'>): Tone => a.verdict ? ({ real: 'bad', unsure: 'warn', known: 'ok', noise: 'ok', recovered: 'ok' } as Record<string, Tone>)[a.verdict] ?? 'muted' : isOpen(a) ? 'blue' : 'muted'
/** The page reason as the log writes it, without its prefix. */
export const plain = (t: string | null | undefined) => String(t ?? '').replace(/^(?:CALLING|PAGED) YOU: /, '')
