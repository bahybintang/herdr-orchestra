import { useSyncExternalStore } from 'react'
import { toast } from 'sonner'
import { api, ApiError } from './api'
import { now } from './time'
import type { Draft } from './types'
import { AT_ONCE, DID, ownOf, wordsFor } from './drafts'

// One controller for the list and the open item, because both show the same draft.
// An answer that can be undone waits here for UNDO ms. It stays here after that, so a slow refresh cannot bring the buttons back.
const UNDO = 6000
export interface Answer { n: number; yes: boolean; said: string; phase: 'pending' | 'sending' | 'sent'; at: number; own: boolean }
interface Job { path: string; body: { n: number; done?: true; hours?: number }; news?: string; timer: number; refresh: () => Promise<void> }

const answers = new Map<number, Answer>(), jobs = new Map<number, Job>(), errors = new Map<number, string>(), listeners = new Set<() => void>()
let version = 0, last = -Infinity, undone: { n: number } | null = null
const emit = () => { version++; listeners.forEach(f => f()) }
const subscribe = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f) } }

/** Re-renders on every change here. `undone` is a new object per undo, so an effect can move the focus back. */
export function useAnswers() { useSyncExternalStore(subscribe, () => version); return { answers, errors, undone } }

/** open: it needs an answer. busy: the agent posts or saves it. answered: it was answered here and the agent's word on it is not in yet. closed: over. */
export function standing(d: Draft, stateAt: number): 'open' | 'busy' | 'answered' | 'closed' {
  const a = answers.get(d.n), asks = d.status === 'waiting' || d.status === 'failed'
  if (a && a.phase !== 'sent') return 'answered'
  if (d.status === 'posting' || d.status === 'saving') return 'busy'
  if (!asks) return 'closed'
  // Only a "failed" that the agent reported after the request is a new failure. A "waiting" is always an old picture.
  return a && !(d.status === 'failed' && stateAt > a.at + .3) ? 'answered' : 'open'
}

/** False when it was not taken: answered already, or the second half of a double click, which would land on the next draft. */
export function answer(d: Draft, yes: boolean, refresh: () => Promise<void>, more: { hours?: number } = {}) {
  const old = answers.get(d.n), t = performance.now()
  if (t - last < 400 || old && old.phase !== 'sent') return false
  last = t
  const own = ownOf(d), w = wordsFor(d), said = yes ? w.didYes : w.didNo
  answers.set(d.n, { n: d.n, yes, said, phase: 'pending', at: 0, own: yes && !!own }); errors.delete(d.n)
  // One guard each: what the agent sends had its second click, the rest can be undone. A no to a thread post cannot wait, because the agent may post that one by itself.
  const sends = yes && !!own, wait = sends || !yes && d.kind === 'internal_thread' ? 0 : UNDO
  jobs.set(d.n, { path: yes && own ? own : '/api/outbox', body: yes && !own ? { n: d.n, done: true } : { n: d.n, ...yes ? more : {} }, news: yes && AT_ONCE.includes(d.kind) ? DID[d.kind] : undefined, refresh, timer: window.setTimeout(() => void send(d.n), wait) })
  if (!sends && !wait) toast(said)
  else if (wait) toast(said, { id: 'draft-' + d.n, duration: UNDO, classNames: { toast: 'pointer-events-auto' }, action: { label: 'Undo', onClick: () => undo(d.n) } })
  emit(); return true
}

export function undo(n: number) {
  const job = jobs.get(n); if (!job) return
  clearTimeout(job.timer); jobs.delete(n); answers.delete(n); undone = { n }; toast.dismiss('draft-' + n); emit()
}

async function leave(path: string, body: unknown) {
  const r = await fetch(path, { method: 'POST', keepalive: true, headers: { 'X-Oncall': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).catch(() => { throw new ApiError('The agent cannot be reached.', true) })
  const j = await r.json().catch(() => null) as { error?: string } | null
  if (!r.ok || j?.error) throw new ApiError(j?.error ?? `The agent answered with status ${r.status}.`)
}

async function send(n: number, leaving = false) {
  const job = jobs.get(n), a = answers.get(n); if (!job || !a) return
  clearTimeout(job.timer); jobs.delete(n); answers.set(n, { ...a, phase: 'sending' }); toast.dismiss('draft-' + n); emit()
  try {
    await (leaving ? leave : api)(job.path, job.body)
    answers.set(n, { ...a, phase: 'sent', at: now() })
    if (job.news) toast.success(job.news)
  } catch (e) {
    const why = (e instanceof ApiError && e.lost ? 'Your answer may not have reached the agent. ' : 'The agent did not take your answer: ') + (e as Error).message
    answers.delete(n); errors.set(n, why); toast.error(why)
  }
  emit(); void job.refresh()
}

const flush = () => { for (const n of [...jobs.keys()]) void send(n, true) }
addEventListener('pagehide', flush)
document.addEventListener('visibilitychange', () => { if (document.hidden) flush() })
