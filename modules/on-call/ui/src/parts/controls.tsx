import { CheckIcon, ChevronDownIcon, LoaderCircleIcon, MinusIcon, MousePointerClickIcon, PlusIcon } from 'lucide-react'
import { createContext, use, useEffect, useId, useRef, useState, type ComponentProps, type KeyboardEvent, type ReactNode } from 'react'
import { Select as S } from 'radix-ui'
import { cx } from '../lib/cx'

export const Spin = ({ className }: { className?: string }) => <LoaderCircleIcon aria-hidden className={cx('spin size-4 shrink-0', className)} />

type Kind = 'main' | 'line' | 'bare' | 'red'
export type ButtonProps = ComponentProps<'button'> & { kind?: Kind; busy?: boolean; off?: boolean; icon?: boolean }
/** `off` keeps it in the tab order, so its reason can be read. `icon`: only a sign, with its words in `aria-label`. */
export function Button({ kind = 'line', busy, off, icon, className, children, onClick, ...p }: ButtonProps) {
  return <button type="button" {...p} title={p.title ?? (icon ? p['aria-label'] : undefined)} aria-disabled={off || busy || undefined} aria-busy={busy || undefined} className={cx('btn', 'btn-' + kind, icon && 'btn-icon', className)}
    onClick={e => { if (off || busy) { e.preventDefault(); return } onClick?.(e) }}>{busy ? <Spin /> : null}{busy && icon ? null : children}</button>
}

export const Out = ({ href, kind = 'line', className, children }: { href: string; kind?: Kind; className?: string; children: ReactNode }) => <a href={href} target="_blank" rel="noreferrer" className={cx('btn', 'btn-' + kind, className)}>{children}</a>

const Note = createContext<(note: Said) => void>(() => {})
/** What a second click would do. `plain`: only the words, because the button itself shows the pointer and the bar. */
export type Said = { text: string; plain?: boolean } | null
/** It stands below what was clicked, never above it, so that the button stays under the pointer. */
export function Again({ note, className }: { note: Said; className?: string }) {
  return <div role="status" className={cx(note && className)}>{note?.plain && <p className="text-small text-warn [overflow-wrap:anywhere]">{note.text}</p>}{note && !note.plain && <p className="flex w-fit max-w-full items-center gap-2 rounded-control border border-warn bg-warn/15 px-2.5 py-1.5 text-small font-medium text-fg"><MousePointerClickIcon aria-hidden className="size-4 shrink-0 text-warn" />
    <span className="min-w-0 [overflow-wrap:anywhere]">{note.text}</span><span aria-hidden className="h-1 w-9 shrink-0 overflow-hidden rounded-full bg-warn/25"><span className="fuse block h-full rounded-full bg-warn" /></span></p>}</div>
}
/** Buttons in a row. What a second click would do stands below them. */
export function Actions({ children, className }: { children: ReactNode; className?: string }) {
  const [note, set] = useState<Said>(null)
  return <Note value={set}><div className={className}><div className="flex flex-wrap items-center gap-2">{children}</div><Again note={note} className="pt-2" /></div></Note>
}
export const NoteSlot = Note

/** Asks once more, for four seconds. For what is sent, given away, opened to others, stopped or lost. */
export function useTwice(sure: string, run: () => void, on = true, plain = false) {
  const [armed, set] = useState(false), note = use(Note), timer = useRef(0)
  const calm = () => { clearTimeout(timer.current); set(false); note(null) }
  useEffect(() => () => { clearTimeout(timer.current); note(null) }, [note])
  return { armed, click: () => { if (!on || armed) { calm(); run() } else { set(true); note({ text: sure, plain }); timer.current = window.setTimeout(calm, 4000) } } }
}
export function Twice({ sure, run, ask = true, ...p }: Omit<ButtonProps, 'onClick'> & { sure: string; run: () => void; ask?: boolean }) {
  const { armed, click } = useTwice(sure, run, ask, true)
  return <Button {...p} className={cx(p.className, armed && 'again')} onClick={click}>{armed && <MousePointerClickIcon aria-hidden />}{p.children}</Button>
}

export function Switch({ on, set, name, off, busy, again }: { on: boolean; set: (on: boolean) => void; name: string; off?: boolean; busy?: boolean; again?: boolean }) {
  return <button type="button" role="switch" aria-checked={on} aria-label={name} aria-disabled={off || busy || undefined} onClick={() => { if (!off && !busy) set(!on) }}
    className={cx('relative h-[18px] w-8 shrink-0 rounded-full border transition-colors after:absolute after:-inset-3 forced-colors:border-2', again ? 'again border-transparent bg-warn' : on ? 'border-transparent bg-accent' : 'border-field bg-selected', (off || busy) && 'opacity-45')}>
    <span className={cx('absolute top-px left-px grid size-3.5 place-items-center rounded-full bg-white shadow-sm shadow-black/30 transition-transform forced-colors:bg-current', on && 'translate-x-3.5', busy && 'animate-pulse')}>{again && <MousePointerClickIcon aria-hidden className="size-2.5 text-black" />}</span></button>
}
/** A switch that asks once more before one of its two values. */
export function SwitchTwice({ sure, asks, ...p }: Parameters<typeof Switch>[0] & { sure: string; asks: (next: boolean) => boolean }) {
  const { armed, click } = useTwice(sure, () => p.set(!p.on), asks(!p.on))
  return <Switch {...p} set={click} again={armed} />
}

export type Options = readonly (readonly [string, string])[]
export function Segmented({ options, value, set, name, off, className }: { options: Options; value: string; set: (v: string) => void; name: string; off?: boolean; className?: string }) {
  const id = useId()
  return <div role="radiogroup" aria-label={name} className={cx('inline-flex h-8 max-w-full shrink-0 rounded-control border border-field p-0.5 pointer-coarse:h-9', off && 'opacity-50', className)}>{options.map(([v, label]) =>
    <label key={v} className={cx('relative flex flex-1 cursor-pointer items-center justify-center rounded-row px-2.5 text-body whitespace-nowrap has-focus-visible:outline-2 has-focus-visible:outline-accent', v === value ? 'bg-selected font-medium text-fg' : 'text-muted hover:text-fg')}>
      <input type="radio" name={id} value={v} checked={v === value} disabled={off} onChange={() => set(v)} className="absolute inset-0 cursor-pointer opacity-0" />{label}</label>)}</div>
}

export function Select({ options, value, set, name, off, className }: { options: Options; value: string; set: (v: string) => void; name: string; off?: boolean; className?: string }) {
  return <S.Root value={value} onValueChange={set} disabled={off}>
    <S.Trigger aria-label={name} className={cx('field flex items-center justify-between gap-2 text-left disabled:text-dim', className)}><span className="min-w-0 truncate"><S.Value /></span><S.Icon asChild><ChevronDownIcon className="size-4 shrink-0 text-muted" /></S.Icon></S.Trigger>
    <S.Portal><S.Content position="popper" sideOffset={4} collisionPadding={12} className="menu max-h-(--radix-select-content-available-height) min-w-(--radix-select-trigger-width) max-w-[calc(100vw-1.5rem)]"><S.Viewport>
      {options.map(([v, label]) => <S.Item key={v || '-'} value={v} className="menu-row pr-8 relative"><span className="min-w-0 [overflow-wrap:anywhere]"><S.ItemText>{label}</S.ItemText></span><S.ItemIndicator className="absolute right-2"><CheckIcon className="size-4" /></S.ItemIndicator></S.Item>)}
    </S.Viewport></S.Content></S.Portal></S.Root>
}

/** What was typed as a number, or null when it cannot be used. Money takes a point or a comma. */
export function numberIn(typed: string, low: number, high: number, decimals = 0): number | null {
  const s = decimals ? typed.trim().replace(',', '.') : typed.trim(), n = Number(s)
  return (decimals ? new RegExp(`^\\d{1,6}(\\.\\d{1,${decimals}})?$`) : /^\d{1,6}$/).test(s) && n >= low && n <= high ? n : null
}
/** A number: type it, or use minus and plus. `set` gets how long to wait for the next click. Text that cannot be used stays, is not saved, and what is allowed stands below it. */
/** How long a mute lasts. null: what is typed cannot be used, so the button beside it waits. */
export function Hours({ value, set, usual }: { value: number | null; set: (n: number | null) => void; usual: number }) {
  return <div className="flex items-center gap-3"><span className="text-small text-muted">Mute for</span><Stepper name="Mute for" unit="h" low={1} high={168} value={value ?? usual} set={set} typing={set} /></div>
}
export function Stepper({ value, set, typing, low, high, step = 1, decimals = 0, unit, before, name, off }: { value: number; set: (n: number, wait: number) => void; typing?: (n: number | null) => void; low: number; high: number; step?: number; decimals?: number; unit?: string; before?: string; name: string; off?: boolean }) {
  const [typed, setTyped] = useState<string | null>(null), [bad, setBad] = useState(false), id = useId(), now = typed ?? String(value), box = useRef<HTMLInputElement>(null), back = useRef(false)
  const done = () => { setTyped(null); setBad(false); if (typed !== null) typing?.(saved.current) }, saved = useRef(value); if (typed === null) saved.current = value
  const take = () => { if (typed === null || back.current) return true; const n = numberIn(typed, low, high, decimals); if (n === null) { setBad(true); return false } done(); if (typing || n !== value) set(n, 0); return true }
  const by = (d: number) => { const from = (typed !== null ? numberIn(typed, low, high, decimals) : null) ?? value; done(); set(Number(Math.max(low, Math.min(high, from + d)).toFixed(decimals)), 800) }
  const leave = () => { const el = box.current, win = el?.closest<HTMLElement>('[data-window]'); if (win) win.focus({ preventScroll: true }); else el?.blur() }
  const key = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') { e.preventDefault(); if (take()) leave() }      // never the form around it
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(); back.current = true; leave(); back.current = false }      // the saved number is back, the window stays
    else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); if (!off) by(e.key === 'ArrowUp' ? step : -step); requestAnimationFrame(() => box.current?.select()) }
  }
  const end = 'grid w-8 place-items-center text-muted hover:bg-hover hover:text-fg aria-disabled:text-dim pointer-coarse:w-10'
  return <div className="flex flex-col items-end gap-1"><div role="group" aria-label={name} className={cx('inline-flex h-8 shrink-0 overflow-hidden rounded-control border pointer-coarse:h-9', bad ? 'border-bad' : 'border-field focus-within:border-accent', off && 'opacity-50')}>
    <button type="button" tabIndex={-1} aria-label="Less" aria-disabled={off || value <= low || undefined} className={end} onClick={() => { if (!off) by(-step) }}><MinusIcon className="size-4" /></button>
    <label className="flex min-w-16 cursor-text items-center justify-center gap-1 border-x border-field px-2"><span className="text-muted empty:hidden">{before}</span>
      <input ref={box} data-number value={now} disabled={off} aria-label={unit ? `${name}, ${unit}` : name} aria-invalid={bad || undefined} aria-describedby={bad ? id : undefined} inputMode={decimals ? 'decimal' : 'numeric'} enterKeyHint="done" autoComplete="off" spellCheck={false}
        style={{ width: `calc(${Math.max(1, now.length)}ch + 2px)` }} className="h-full bg-transparent text-center text-body tabular-nums outline-none pointer-coarse:text-[16px]"
        onFocus={e => e.target.select()} onChange={e => { setTyped(e.target.value); setBad(false); typing?.(numberIn(e.target.value, low, high, decimals)) }} onBlur={take} onKeyDown={key} />
      <span className="text-muted empty:hidden">{unit}</span></label>
    <button type="button" tabIndex={-1} aria-label="More" aria-disabled={off || value >= high || undefined} className={end} onClick={() => { if (!off) by(step) }}><PlusIcon className="size-4" /></button></div>
    {bad && <p id={id} role="alert" className="text-small text-bad">{decimals ? '' : 'Whole number, '}{low} to {high}</p>}</div>
}
