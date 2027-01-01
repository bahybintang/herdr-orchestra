import { useSyncExternalStore } from 'react'

export type Theme = 'system' | 'light' | 'dark'
const KEY = 'oncall-theme', night = matchMedia('(prefers-color-scheme: dark)'), subs = new Set<() => void>()
const read = (): Theme => { try { const t = localStorage.getItem(KEY); return t === 'light' || t === 'dark' ? t : 'system' } catch { return 'system' } }
let theme = read()
const isDark = () => theme === 'dark' || theme === 'system' && night.matches
const apply = () => { document.documentElement.classList.toggle('dark', isDark()); document.querySelector('meta[name=theme-color]')?.setAttribute('content', isDark() ? '#101114' : '#fafafa'); subs.forEach(f => f()) }
apply(); night.addEventListener('change', apply)

const follow = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }
export const useTheme = () => useSyncExternalStore(follow, () => theme)
export const useDark = () => useSyncExternalStore(follow, isDark)
export function setTheme(t: Theme) { theme = t; try { localStorage.setItem(KEY, t) } catch { /* it lasts until the page is reloaded */ } apply() }
