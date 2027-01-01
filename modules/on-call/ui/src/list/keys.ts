import { useEffect } from 'react'
import { orderNow } from '../lib/order'
import { back, current, go, to } from '../lib/route'

const typing = (t: EventTarget | null) => t instanceof Element && !!t.closest('input:not([type=radio]),textarea,[contenteditable=true],[role=listbox],[role=menu],[role=combobox],[role=dialog]:not([data-window])')

/** `/` searches, `j` and `k` go through the list, Escape goes one step back, `?` shows these keys. */
export function useKeys(search: React.RefObject<HTMLInputElement | null>) {
  useEffect(() => {
    const press = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'Escape') {
        const f = document.activeElement as HTMLElement | null
        if (f?.matches('input:not([type=radio]),textarea')) f.blur(); else back()
        return
      }
      if (typing(e.target)) return
      const r = current()
      if (e.key === '?') { e.preventDefault(); go(to('settings', 'keys')); return }
      if (r.page === 'settings') return
      if (e.key === '/') { e.preventDefault(); if (r.page !== 'home' && matchMedia('(width < 64rem)').matches) back(); setTimeout(() => { search.current?.focus(); search.current?.select() }, 40); return }
      const step = { j: 1, k: -1 }[e.key]; if (!step) return
      e.preventDefault()
      const all = orderNow(), i = all.indexOf(r.hash), next = all[i < 0 ? step > 0 ? 0 : all.length - 1 : i + step]; if (!next) return
      go(next); document.querySelector(`a[href="${CSS.escape(next)}"]`)?.scrollIntoView({ block: 'nearest' })
    }
    addEventListener('keydown', press); return () => removeEventListener('keydown', press)
  }, [search])
}
