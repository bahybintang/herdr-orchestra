import { useEffect, useState } from 'react'

let skew = 0
export const setSkew = (server: number) => { skew = server - Date.now() / 1000 }
/** Seconds, on the agent's clock. */
export const now = () => Date.now() / 1000 + skew
export function useNow(every = 1000) { const [t, set] = useState(now); useEffect(() => { const i = setInterval(() => set(now()), every); return () => clearInterval(i) }, [every]); return t }

const H24 = { hour12: false, hour: '2-digit', minute: '2-digit' } as const
export const hm = (t: number) => new Date(t * 1000).toLocaleTimeString([], H24)
export const hms = (t: number) => new Date(t * 1000).toLocaleTimeString([], { ...H24, second: '2-digit' })
const date = (t: number, long: boolean) => new Date(t * 1000).toLocaleDateString('en-GB', { weekday: long ? 'long' : 'short', day: 'numeric', month: long ? 'long' : 'short' }).replace(',', '')
const same = (t: number, days = 0) => { const d = new Date(now() * 1000); d.setDate(d.getDate() + days); return new Date(t * 1000).toDateString() === d.toDateString() }
export const day = (t: number) => same(t) ? 'Today' : same(t, -1) ? 'Yesterday' : date(t, true)
/** Today 14:05, Mon 4 Jan 14:05 */
/** In the middle of a sentence. */
export const since = (t: number) => when(t).replace(/^Today/, 'today').replace(/^Yesterday/, 'yesterday')
export const when = (t: number) => (same(t) ? 'Today' : same(t, 1) ? 'Tomorrow' : date(t, false)) + ' ' + hm(t)
/** The same inside a sentence, where today needs no word. */
export const at = (t: number) => same(t) ? hm(t) : same(t, 1) ? 'tomorrow ' + hm(t) : date(t, false) + ' ' + hm(t)
/** from … to …, with the day once when both are on the same one */
export const between = (from: number, to: number) => `from ${at(from)} to ${date(from, false) === date(to, false) ? hm(to) : at(to)}`
/** 4:07, or 1:02:09 */
export const span = (s: number) => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, '0'); return h ? `${h}:${String(m).padStart(2, '0')}:${x}` : `${m}:${x}` }
/** now, 5m, 3h, 2d */
export const age = (t: number) => { const s = now() - t; return s < 60 ? 'now' : s < 3600 ? `${Math.floor(s / 60)}m` : s < 172800 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d` }
export const ago = (t: number) => { const a = age(t); return a === 'now' ? 'just now' : a + ' ago' }
export const took = (s: number) => s < 60 ? `${Math.round(s)}s` : s < 3600 ? `${Math.round(s / 60)}m` : `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`

const pad = (n: number) => String(n).padStart(2, '0')
/** "13:01 UTC" becomes "20:01 (13:01 UTC)", so the page has one clock. A time with a date before it stays as it is. For reading only: never for text that gets sent. */
export function localTimes(text: string) {
  const off = -new Date().getTimezoneOffset(); if (!off) return text
  const shift = (x: string) => { const [h, m] = x.split(':').map(Number), t = (h * 60 + m + off + 2880) % 1440; return pad(Math.floor(t / 60)) + ':' + pad(t % 60) + x.slice(5) }
  return text.replace(/(?<!\d{4}-\d\d-\d\d[ T])(?<![\d:])([01]\d|2[0-3])(:[0-5]\d(?::[0-5]\d)?)(?:( ?(?:-|to|and) ?)((?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?))? ?(?:UTC|Z)\b/g,
    (_, h, m, mid, b) => b ? `${shift(h + m)}${mid}${shift(b)} (${h + m}${mid}${b} UTC)` : `${shift(h + m)} (${h + m} UTC)`)
}
