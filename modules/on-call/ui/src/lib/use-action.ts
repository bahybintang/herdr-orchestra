import { useCallback, useRef, useState } from 'react'
import { toast } from 'sonner'
import { useAgent } from './agent'

/** One click, one call: a second click while it runs does nothing, an error becomes a toast, and the page refreshes after it. */
export function useAction() {
  const [busy, set] = useState(false), lock = useRef(false), { refresh } = useAgent()
  const run = useCallback(async (work: () => Promise<unknown>, done?: string) => {
    if (lock.current) return false
    lock.current = true; set(true)
    try { await work(); if (done) toast(done); await refresh(); return true } catch (e) { toast.error((e as Error).message); return false } finally { lock.current = false; set(false) }
  }, [refresh])
  return { busy, run }
}

export async function copyText(text: string) {
  if (navigator.clipboard) try { await navigator.clipboard.writeText(text); return } catch { /* falls through to the old way */ }
  // Over Tailscale the page is plain http, where the clipboard API does not exist. A modal keeps the focus, so the field goes inside it.
  const back = document.activeElement as HTMLElement | null, t = document.createElement('textarea')
  t.value = text; t.readOnly = true; t.style.cssText = 'position:fixed;opacity:0'
  ;(back?.closest('[role=dialog],[role=alertdialog]') ?? document.body).append(t); t.select()
  const ok = document.execCommand('copy'); t.remove(); back?.focus()
  if (!ok) throw new Error('This browser did not allow copying. Select the text and copy it yourself.')
}
