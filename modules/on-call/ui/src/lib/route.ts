import { useSyncExternalStore } from 'react'

// One address for everything that can be open: #/alert/<id>, #/draft/<n>, #/repeat/<key>, #/day, #/agents, #/connections/<part>, #/settings/<group>. Nothing open is the list.
export type Page = 'home' | 'alert' | 'draft' | 'repeat' | 'day' | 'agents' | 'connections' | 'settings'
export interface Route { page: Page; id: string; hash: string }
const PAGES: Page[] = ['alert', 'draft', 'repeat', 'day', 'agents', 'connections', 'settings'], HOME: Route = { page: 'home', id: '', hash: '#/' }

export function parse(hash: string): Route {
  const m = hash.match(/^#\/(\w+)(?:\/(.+))?$/), page = m?.[1] as Page
  if (m && PAGES.includes(page)) try { return { page, id: decodeURIComponent(m[2] ?? ''), hash } } catch { /* a broken link opens the list */ }
  return HOME
}
export const to = (page: Page, id = '') => `#/${page}${id ? '/' + encodeURIComponent(id) : ''}`

const narrow = matchMedia('(width < 64rem)'), subs = new Set<() => void>(), follow = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }
/** `depth`: how many steps the browser's Back can take inside this page. `under`: what Settings covers. */
interface Mark { depth: number; under: string }
const mark = (): Mark => ({ depth: history.state?.depth ?? 0, under: history.state?.under ?? '#/' })
let route = parse(location.hash), under = parse(mark().under)
const read = () => { const before = route; route = parse(location.hash); under = parse(mark().under); if (route.hash !== before.hash) subs.forEach(f => f()) }
addEventListener('popstate', read); addEventListener('hashchange', read); narrow.addEventListener('change', () => subs.forEach(f => f()))

export const useRoute = () => useSyncExternalStore(follow, () => route)
/** What stands in the main area: the page itself, or the one below Settings. */
export const useMain = () => useSyncExternalStore(follow, () => route.page === 'settings' ? under : route)
export const useNarrow = () => useSyncExternalStore(follow, () => narrow.matches)
export const current = () => route

const level = (r: Route) => r.page === 'home' ? 0 : r.page === 'settings' ? r.id && narrow.matches ? 4 : 3 : r.page === 'connections' && r.id && narrow.matches ? 2 : 1
/** Deeper is a new step for Back; from one alert to the next is not, so Back always closes. */
export function go(hash: string) {
  const next = parse(hash), m = mark(); if (next.hash === route.hash) return
  const below = next.page === 'settings' ? route.page === 'settings' ? m.under : route.hash : '#/'
  if (level(next) > level(route)) history.pushState({ depth: m.depth + 1, under: below }, '', next.hash)
  else history.replaceState({ depth: m.depth, under: below }, '', next.hash)
  read()
}
export function back() {
  if (route.page === 'home') return
  const was = route.hash
  if (mark().depth > 0) history.back()
  else { history.replaceState({ depth: 0, under: '#/' }, '', route.page === 'settings' ? mark().under : '#/'); read() }
  setTimeout(() => { if (document.activeElement === document.body || !document.activeElement) document.querySelector<HTMLElement>(`a[href="${CSS.escape(was)}"], [data-home]`)?.focus({ preventScroll: true }) }, 60)
}
// Every link on the page goes through here, so they stay plain links that can be copied or opened in a new tab.
document.addEventListener('click', e => {
  const a = (e.target as Element | null)?.closest?.<HTMLAnchorElement>('a[href^="#/"]')
  if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
  e.preventDefault(); go(a.getAttribute('href')!)
})
