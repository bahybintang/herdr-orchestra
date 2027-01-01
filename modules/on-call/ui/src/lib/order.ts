import { useSyncExternalStore } from 'react'

/** The addresses in the list, in its order, for "3 of 58" and the way to the next one. */
let order: string[] = []
const subs = new Set<() => void>()
export function setOrder(next: string[]) { if (next.length === order.length && next.every((h, i) => h === order[i])) return; order = next; subs.forEach(f => f()) }
export const useOrder = () => useSyncExternalStore(f => { subs.add(f); return () => { subs.delete(f) } }, () => order)
export const orderNow = () => order
/** What the list shows: "" is everything. The day's page sets a verdict here. */
export const showVerdict = (verdict: string) => { dispatchEvent(new CustomEvent('list-filter', { detail: verdict })) }
