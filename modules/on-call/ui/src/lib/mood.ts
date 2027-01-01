import type { ApiError } from './api'
import { isMine, isOpen, isWaiting, plural } from './alerts'
import { at, hm, hms, now } from './time'
import { tools } from './tools'
import type { AgentState, Tone } from './types'

export type Mode = 'auto' | 'on' | 'off'
export const modeOf = (e: AgentState['enabled']): Mode => e.on ? e.force ? 'on' : 'auto' : 'off'
export interface Mood { name: string; help: string; tone: Tone; old?: boolean }

/** The first row of the list: how the agent is, in the words of the Herdr app. */
export function moodOf(s: AgentState | null, error: ApiError | null, last: number): Mood {
  if (error?.auth) return { name: 'Your session has ended', help: 'Reload the page and enter the password.', tone: 'bad', old: true }
  if (error) return { name: 'No answer from the agent', help: `${last ? `Everything here is from ${hms(last)}. ` : ''}If it has stopped, ${tools.usual}, about 3 minutes later.`, tone: 'bad', old: true }
  if (!s) return { name: 'On-call', help: 'Loading the state…', tone: 'muted' }
  const e = s.enabled
  if ((e.on || s.on_duty) && s.heartbeat && s.now - s.heartbeat > 150) return { name: 'The agent has stopped working', help: `Last sign of life at ${hms(s.heartbeat)}. Its alerts are handed back, and ${tools.usual}.`, tone: 'bad', old: true }
  if (s.on_duty && !e.on) return { name: 'Turning off', help: `It hands open alerts back to ${tools.who}.`, tone: 'warn' }
  if (s.ready) {
    const n = s.active.filter(a => isOpen(a) && !a.lead).length
    return { name: 'On duty', help: `${s.duty_since ? `Since ${at(s.duty_since)}` : 'Now'} in ${tools.who}. ${n ? `${plural(n, 'investigation')} running.` : 'Nothing is being investigated.'}`, tone: 'muted' }
  }
  if (e.on && (s.primary || e.force)) return { name: 'Going on duty', help: `Until it is ready, ${tools.usual}.`, tone: 'warn' }
  if (e.on) return s.primary == null ? { name: 'Reading the on-call schedule', help: 'This takes a few seconds.', tone: 'muted' } : { name: 'Standing by', help: 'You are not primary now, so it leaves alerts alone.', tone: 'muted' }
  return { name: 'On-call is off', help: `${tools.usual[0].toUpperCase() + tools.usual.slice(1)} about every alert.`, tone: 'muted' }
}
/** Who decides when it works, for the row below it. */
export function planOf(s: AgentState) {
  const e = s.enabled, mode = modeOf(e), end = e.until && e.until > now() ? at(e.until) : null
  if (mode === 'on') return end ? `On until ${end}` : 'On'
  if (mode === 'off') return end ? `Off until ${end}` : 'Off until I turn it on'
  return s.shift ? s.shift.from <= s.now ? `My shifts, now until ${hm(s.shift.to)}` : 'My shifts' : 'My shifts'
}
/** For the browser's tab and for a screen reader: only what is news. */
export function newsOf(s: AgentState | null, m: Mood) {
  const wait = s?.active.filter(isWaiting) ?? [], mine = s?.active.filter(isMine) ?? []
  if (wait.length) return { title: `(${wait.length}) You are needed`, news: `You are needed. ${wait.map(a => a.title).join('. ')}`, loud: true }
  if (m.old) return { title: m.name, news: `${m.name}. ${m.help}`, loud: true }
  return mine.length ? { title: `Yours: ${mine.map(a => '#' + a.tiny).join(', ')}`, news: `You have ${mine.map(a => '#' + a.tiny).join(', ')}`, loud: false } : { title: m.name, news: m.name, loud: false }
}
