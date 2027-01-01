import { ArrowLeftIcon, ChevronRightIcon, UserRoundIcon, XIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { back } from '../lib/route'
import type { Tone } from '../lib/types'
import { cx } from '../lib/cx'
import { Button, NoteSlot, Spin } from './controls'

export const TEXT: Record<Tone, string> = { fg: 'text-fg', muted: 'text-muted', warn: 'text-warn', bad: 'text-bad', ok: 'text-ok', blue: 'text-blue', purple: 'text-purple' }
export const Tag = ({ tone, children }: { tone: Tone; children: ReactNode }) => <span className={cx('tag', TEXT[tone])}>{children}</span>

export const Card = ({ children, className, tone }: { children: ReactNode; className?: string; tone?: 'bad' | 'warn' | 'accent' }) =>
  <div className={cx('card', tone === 'bad' && 'border-bad', tone === 'warn' && 'border-warn', tone === 'accent' && 'border-accent', className)}>{children}</div>
export const Rows = ({ children, label, className }: { children: ReactNode; label?: string; className?: string }) => <div role={label ? 'group' : undefined} aria-label={label} className={cx('card divide-y divide-line overflow-hidden', className)}>{children}</div>

interface Row { name: ReactNode; help?: ReactNode; tone?: Tone; tight?: boolean; wide?: boolean | 'fill'; said?: string | false; bad?: string | false; children?: ReactNode; below?: ReactNode; href?: string; onClick?: () => void; open?: boolean }
/** The one row for a setting, a switch, a connection and a state: name and one line of help at the left, control or state at the right. `wide`: the control goes below the text where there is no room, `fill`: over the whole width. */
export function Setting({ name, help, tone = 'muted', tight, wide, said, bad, children, below, href, onClick, open }: Row) {
  const [note, setNote] = useState<string | null>(null), pad = tight ? 'px-3 py-2' : 'px-4 py-3', leads = !!href || !!onClick
  const text = <span className={cx('min-w-0 flex-1', wide && 'basis-52')}><span className="flex flex-wrap items-center gap-x-2 font-medium [overflow-wrap:anywhere]">{name}{said && <span role="status" className="text-meta font-normal text-ok">{said}</span>}</span>
    {help && <span className={cx('block text-small [overflow-wrap:anywhere]', TEXT[tone])}>{help}</span>}{bad && <span role="alert" className="block text-small text-bad">{bad}</span>}</span>
  const inner = <>{text}{children != null && <span className={cx('flex max-w-full shrink-0 items-center gap-2', wide === 'fill' ? 'max-sm:grow max-sm:flex-wrap' : wide && 'ml-auto')}>{children}</span>}{leads && <ChevronRightIcon aria-hidden className={cx('size-4 shrink-0 text-muted transition-transform', open && 'rotate-90')} />}</>
  const box = cx('flex w-full items-center gap-x-4 gap-y-2 text-left', wide && 'flex-wrap', pad), lead = cx(box, 'hover:bg-hover focus-visible:-outline-offset-2')
  return <NoteSlot value={setNote}><div className={cx(tight && 'min-h-9')}>
    {href ? <a href={href} className={lead}>{inner}</a> : onClick ? <button type="button" aria-expanded={open} className={lead} onClick={onClick}>{inner}</button> : <div className={box}>{inner}</div>}
    <p role="status" className={cx('text-small text-warn', note && (tight ? 'px-3 pb-2' : 'px-4 pb-3'))}>{note}</p>
    {below && <div className={tight ? 'px-3 pt-1 pb-3' : 'px-4 pb-3'}>{below}</div>}
  </div></NoteSlot>
}

/** `quiet`: the title stands in the bar or the tab above already. */
export const Section = ({ title, aside, quiet, children }: { title: ReactNode; aside?: ReactNode; quiet?: boolean; children: ReactNode }) => <section className="space-y-2.5"><div className={quiet ? 'sr-only' : 'flex min-h-[22px] flex-wrap items-center gap-x-3 gap-y-1'}><h2 className="text-title font-semibold">{title}</h2>{aside}</div>{children}</section>
/** The head of a group in a list: name, count, line. */
export const GroupHead = ({ name, count }: { name: string; count?: ReactNode }) => <h2 className="flex items-center gap-2 px-3 pt-4 pb-1.5 text-small text-muted">{name}{count != null && <span>{count}</span>}<span aria-hidden className="h-px flex-1 bg-line" /></h2>
export const Loading = ({ what }: { what: string }) => <p role="status" className="flex items-center gap-2 py-2 text-muted"><Spin />Loading {what}…</p>
export const Says = ({ children, tone = 'muted' }: { children: ReactNode; tone?: Tone }) => <p className={cx('max-w-[72ch] text-small', TEXT[tone])}>{children}</p>

/** Two letters of a customer in a colour of its own, always with the name beside it. */
const INK = ['#22b8cf', '#e8773f', '#6f8ff2', '#9a86f4', '#3fae6d', '#dd6aa0', '#c79a1e', '#5f9bb8']
export const SHIFT = 'Your shift'
export function Letters({ name, size = 18 }: { name: string; size?: number }) {
  if (name === SHIFT) return <UserRoundIcon aria-hidden className="shrink-0 text-muted" style={{ width: size, height: size }} />
  const c = INK[[...name.toLowerCase()].reduce((n, x) => (n * 31 + x.codePointAt(0)!) >>> 0, 7) % INK.length]
  return <span aria-hidden className="inline-grid shrink-0 place-items-center rounded-tag font-semibold" style={{ width: size, height: size, fontSize: size * .5, color: c, background: c + '2e' }}>{name.replace(/[^\p{L}\p{N}]/gu, '').slice(0, 2).toUpperCase() || '?'}</span>
}

/** The top bar of whatever stands in the main area. On a phone it goes back at the left, on a wide screen it closes at the right. */
export function Head({ children, aside, close = true }: { children: ReactNode; aside?: ReactNode; close?: boolean }) {
  return <header className="flex min-h-13 shrink-0 items-center gap-2 border-b px-3 pt-[env(safe-area-inset-top)] lg:px-5">
    {close && <Button kind="bare" icon aria-label="Back" className="lg:hidden" onClick={back}><ArrowLeftIcon /></Button>}
    <div className="flex min-w-0 flex-1 items-center gap-2">{children}</div>{aside}
    {close && <Button kind="bare" icon aria-label="Close" className="max-lg:hidden" onClick={back}><XIcon /></Button>}
  </header>
}
/** The scrolling text below a Head. */
export const Body = ({ children, className }: { children: ReactNode; className?: string }) => <div className="scroll-y min-h-0 flex-1"><div className={cx('mx-auto max-w-[840px] space-y-5 px-3 py-4 lg:px-5', className)}>{children}</div></div>
export const Tabs = ({ tabs, at, name }: { tabs: { id: string; name: string; href: string; dot?: boolean }[]; at: string; name: string }) => <nav aria-label={name} className="mx-auto flex w-full max-w-[840px] shrink-0 gap-1 overflow-x-auto px-3 pt-3 lg:px-5">{tabs.map(x =>
  <a key={x.id} href={x.href} aria-current={x.id === at ? 'page' : undefined} className={cx('btn relative border-transparent', x.id === at ? 'bg-selected text-fg' : 'text-muted hover:bg-hover hover:text-fg')}>{x.name}{x.dot && <span className="size-1.5 rounded-full bg-warn"><span className="sr-only">needs attention</span></span>}</a>)}</nav>
