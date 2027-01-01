import { BotIcon, CableIcon, ChartColumnIcon, ChevronDownIcon, ListFilterIcon, SearchIcon, SettingsIcon, XIcon } from 'lucide-react'
import { Popover } from 'radix-ui'
import { memo, useEffect, useMemo, useRef, useState } from 'react'
import { Button, Select, Spin, type Options } from '../parts/controls'
import { GroupHead, Letters, Loading, Tag } from '../parts/rows'
import { useAgent } from '../lib/agent'
import { cap, VERDICTS } from '../lib/alerts'
import { useAnswers } from '../lib/answers'
import { cx } from '../lib/cx'
import { setOrder } from '../lib/order'
import { linksOf, partsOf, sick } from '../lib/parts'
import { to, useMain, useRoute, type Page } from '../lib/route'
import { age, when } from '../lib/time'
import type { AgentState } from '../lib/types'
import { useAction } from '../lib/use-action'
import { useKeys } from './keys'
import { nowRows, pastRows, type Group, type Row } from './rows'
import { State } from './state'
import { NONE, useHistory, type Filters } from './use-history'

const Line = memo(function Line({ row: r, on, times, open, toggle, inner }: { row: Row; on: boolean; times?: number; open?: boolean; toggle?: () => void; inner?: boolean; clock?: string }) {
  return <li className={cx('relative flex gap-2.5 rounded-row px-3 py-2.5', on ? 'bg-selected' : 'hover:bg-hover', inner && 'ml-7')}>
    {!inner && <Letters name={r.name} />}
    <span className="min-w-0 flex-1">
      <span className="flex gap-2.5"><a href={r.href} aria-current={on ? 'page' : undefined} className="min-w-0 flex-1 after:absolute after:inset-0 after:rounded-row focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-accent"><span className={cx('line-clamp-2 [overflow-wrap:anywhere]', r.loud && 'font-medium')}>{r.title}</span></a>
        <time dateTime={new Date(r.ts * 1000).toISOString()} title={when(r.ts)} className="shrink-0 pt-px text-small text-muted">{age(r.ts)}</time></span>
      <span className="mt-0.5 flex items-center gap-2 text-small text-muted"><span className="min-w-0 flex-1 truncate">{[r.name, r.sub].filter(Boolean).join(', ')}</span>
        {times && <button type="button" aria-expanded={open} aria-label={`${times} times, show each: ${r.title.slice(0, 80)}`} onClick={toggle} className="relative z-1 flex h-[18px] items-center gap-0.5 rounded-tag border px-1.5 text-meta text-muted after:absolute after:-inset-2.5 hover:text-fg">{times} times<ChevronDownIcon aria-hidden className={cx('size-3', open && 'rotate-180')} /></button>}
        {r.tag && <Tag tone={r.tone ?? 'muted'}>{r.tag}</Tag>}</span></span>
  </li>
})

function Groups({ groups, at, open, toggle, partial }: { groups: Group[]; at: string; open: ReadonlySet<string>; toggle: (r: Row) => void; partial?: boolean }) {
  return groups.map((g, i) => <section key={g.name + g.rows[0].key} aria-label={g.name}><GroupHead name={g.name} count={g.rows.reduce((n, r) => n + 1 + (r.more?.length ?? 0), 0) + (partial && i === groups.length - 1 ? '+' : '')} />
    <ul className="px-1.5">{g.rows.flatMap(r => { const all = r.more ? [r, ...r.more] : [r], on = all.some(x => open.has(x.key)); return [
      <Line key={r.key} row={r} on={at === r.href} times={r.more && all.length} open={on} toggle={() => toggle(r)} />, ...on ? r.more?.map(x => <Line key={x.key} row={x} on={at === x.href} inner />) ?? [] : []] })}</ul></section>)
}

const same = (list: string[], name = (v: string) => v): Options => list.map(v => [v, name(v)] as const), ANY = 'any'
function Filter({ filters, set, customers }: { filters: Filters; set: (f: Partial<Filters>) => void; customers: string[] }) {
  const n = [filters.customer, filters.verdict, filters.priority].filter(Boolean).length
  const row = (key: 'customer' | 'verdict' | 'priority', name: string, every: string, options: Options) => <label className="block space-y-1"><span className="text-small text-muted">{name}</span><Select name={name} value={filters[key] || ANY} set={v => set({ [key]: v === ANY ? '' : v })} options={[[ANY, every], ...options]} /></label>
  return <Popover.Root><Popover.Trigger asChild><Button icon aria-label={n ? `Filter, ${n} set` : 'Filter'} className={cx('relative', n > 0 && 'border-accent! text-blue!')}><ListFilterIcon /></Button></Popover.Trigger>
    <Popover.Portal><Popover.Content align="end" sideOffset={6} collisionPadding={12} aria-label="Filter" className="menu w-64 space-y-3 p-3">
      {customers.length > 0 && row('customer', 'Customer', 'All customers', same(customers, cap))}{row('verdict', 'Verdict', 'All verdicts', Object.entries(VERDICTS))}{row('priority', 'Priority', 'All priorities', same(['P1', 'P2', 'P3']))}
      {n > 0 && <Button className="w-full" onClick={() => set({ customer: '', verdict: '', priority: '' })}>Clear the filter</Button>}
    </Popover.Content></Popover.Portal></Popover.Root>
}

/** The pages, at the bottom of the list. What does not exist on this computer has no icon. */
function Pages({ state: s }: { state: AgentState | null }) {
  const at = useRoute(), under = useMain(), links = linksOf(s), p = partsOf(s), bad = s && links.some(x => sick(s, x.id))
  const all: [Page, string, typeof SettingsIcon, string, boolean?][] = [['settings', 'Settings', SettingsIcon, to('settings')], ...links.length ? [['connections', 'Connections', CableIcon, to('connections'), !!bad] as [Page, string, typeof SettingsIcon, string, boolean]] : [],
    ...p.agents ? [['agents', 'Agents', BotIcon, to('agents')] as [Page, string, typeof SettingsIcon, string]] : [], ['day', 'Last 24 hours', ChartColumnIcon, to('day')]]
  return <nav aria-label="Pages" className="flex items-center gap-1 px-2 pb-[max(.375rem,env(safe-area-inset-bottom))] pt-1.5 max-lg:justify-around">{all.map(([page, name, Icon, href, dot]) => {
    const on = at.page === page || page === 'day' && under.page === 'home' && at.page === 'home'
    return <a key={page} href={href} title={name} aria-label={dot ? `${name}, needs attention` : name} aria-current={on ? 'page' : undefined} className={cx('relative flex items-center justify-center gap-1 rounded-control text-muted hover:bg-hover hover:text-fg max-lg:min-w-16 max-lg:flex-col max-lg:px-1 max-lg:py-1.5 lg:size-8', on && 'lg:bg-selected lg:text-fg')}>
      <span className="relative"><Icon aria-hidden className="size-4 max-lg:size-5" />{dot && <span className="absolute -top-0.5 -right-1 size-2 rounded-full bg-warn ring-2 ring-chrome" />}</span><span aria-hidden className="text-meta lg:hidden">{name}</span></a>
  })}</nav>
}
function Usage({ usage }: { usage: AgentState['usage'] }) {
  const all = ([['5 hours', usage?.five_hour], ['Week', usage?.seven_day]] as const).flatMap(([name, u]) => typeof u?.utilization === 'number' ? [[name, Math.round(u.utilization * 100)] as const] : [])
  return all.length > 0 && <p className="flex gap-3 border-t px-4 pt-2 text-small text-muted">Claude{all.map(([name, n]) => <span key={name}>{name} <span className={n >= 90 ? 'text-bad' : n >= 75 ? 'text-warn' : 'text-fg'}>{n}%</span></span>)}</p>
}

const STEP = 30
export function List() {
  const { state: s } = useAgent(), [filters, setFilters] = useState<Filters>(NONE), { data, filtered, busy, older, retry } = useHistory(filters), { run, busy: fetching } = useAction(), at = useMain().hash
  const { answers } = useAnswers(), search = useRef<HTMLInputElement>(null), [max, setMax] = useState(STEP), [open, setOpen] = useState<ReadonlySet<string>>(new Set()), set = (f: Partial<Filters>) => setFilters(o => ({ ...o, ...f }))
  useEffect(() => setMax(STEP), [data?.key]); useKeys(search)
  useEffect(() => { const f = (e: Event) => setFilters({ ...NONE, verdict: (e as CustomEvent<string>).detail }); addEventListener('list-filter', f); return () => removeEventListener('list-filter', f) }, [])
  // By member, not by the first line: a new repeat becomes the first, and an open one must stay open.
  const toggle = (r: Row) => setOpen(o => { const n = new Set(o), all = [r, ...r.more ?? []], on = !all.some(x => o.has(x.key)); for (const x of all) if (on) n.add(x.key); else n.delete(x.key); return n })

  const live = useMemo(() => s && !filtered ? nowRows(s) : null, [s, filtered, answers.size, [...answers.values()].map(a => a.phase).join()])
  const past = useMemo(() => {
    const rows = data?.key === '' || filtered ? data?.rows ?? [] : [], fresh = filtered ? [] : (s?.timeline ?? []).filter(a => !rows.some(r => r.id === a.id)).sort((a, b) => b.created - a.created)
    return [...fresh, ...rows].filter(a => !live?.shown.has(a.id))
  }, [data, filtered, s?.timeline, live])
  const groups = useMemo(() => pastRows(past.slice(0, max), filtered || !s ? null : s.now - 86400), [past, max, filtered, s && Math.floor(s.now / 60)])
  const order = useMemo(() => [...live?.needed ?? [], ...live?.rest ?? [], ...groups].flatMap(g => g.rows.flatMap(r => [r.href, ...r.more?.map(x => x.href) ?? []])), [live, groups])
  useEffect(() => setOrder([...new Set(order)]), [order])
  const hidden = past.length - Math.min(max, past.length), more = async () => { if (!hidden && !await run(older)) return; setMax(m => m + STEP * 2) }, ready = !!data && (filtered || !!s)

  return <div className="flex h-full min-h-0 flex-col bg-chrome">
    <header className="flex min-h-13 shrink-0 items-center px-4 pt-[env(safe-area-inset-top)]"><h1 tabIndex={-1} data-home className="text-title font-semibold">On-call</h1></header>
    <form role="search" aria-label="Alerts" onSubmit={e => e.preventDefault()} className="flex shrink-0 gap-2 px-3 pb-2">
      <span className="relative min-w-0 flex-1"><span className="pointer-events-none absolute inset-y-0 left-2.5 grid place-items-center text-muted">{busy && data ? <Spin /> : <SearchIcon aria-hidden className="size-4" />}</span>
        <input ref={search} type="search" name="q" aria-label="Search all alerts" aria-keyshortcuts="/" placeholder="Search all alerts" autoComplete="off" spellCheck={false} value={filters.q} onChange={e => set({ q: e.target.value })} className="field pl-8 [&::-webkit-search-cancel-button]:hidden" />
        {filters.q ? <button type="button" aria-label="Clear the search" onClick={() => { set({ q: '' }); search.current?.focus() }} className="absolute inset-y-0 right-0 grid w-8 place-items-center text-muted hover:text-fg"><XIcon className="size-4" /></button> : <kbd aria-hidden className="kbd absolute top-1.5 right-1.5 pointer-coarse:hidden">/</kbd>}</span>
      <Filter filters={filters} set={set} customers={s?.customers ?? []} />
    </form>
    <div className="scroll-y min-h-0 flex-1 pb-4" aria-busy={busy}>
      {live && <Groups groups={live.needed} at={at} open={open} toggle={toggle} />}
      {!filtered && <div className={live?.needed.length ? 'pt-3' : ''}><State /></div>}
      {live && <Groups groups={live.rest} at={at} open={open} toggle={toggle} />}
      {!ready && !data?.error && <div className="px-4 pt-3"><Loading what="the alerts" /></div>}
      {data?.error && <div role="alert" className="space-y-2 px-4 pt-4"><p>Could not load the alerts. {data.error}</p><Button busy={busy} onClick={retry}>Try again</Button></div>}
      {ready && <div className={cx('transition-opacity', busy && filtered && 'opacity-60')}><Groups groups={groups} at={at} open={open} toggle={toggle} partial={filtered && (data.more || hidden > 0)} /></div>}
      {ready && !data.error && !past.length && <div className="space-y-3 px-4 pt-4 text-muted"><p>{!filtered ? live && order.length ? '' : 'No alerts yet. Every alert that the agent sees is kept here.' : filters.q ? `No match for “${filters.q}”` : 'No alert matches the filter.'}</p>{filtered && <Button onClick={() => setFilters(NONE)}>Show all alerts</Button>}</div>}
      {ready && !data.error && (hidden > 0 || data.more) && <div className="px-3 pt-3"><Button className="w-full" busy={fetching} onClick={() => void more()}>Show more</Button></div>}
    </div>
    <Usage usage={s?.usage ?? null} /><Pages state={s} />
  </div>
}
