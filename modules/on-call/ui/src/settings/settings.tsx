import { ArrowLeftIcon, BellIcon, BookOpenIcon, CloudIcon, KeyboardIcon, LaptopIcon, MessageSquareIcon, NetworkIcon, PhoneIcon, PlusIcon, SearchIcon, SlidersHorizontalIcon, XIcon, type LucideIcon } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { api } from '../lib/api'
import { cap } from '../lib/alerts'
import { cx } from '../lib/cx'
import { back, go, to, useNarrow, useRoute } from '../lib/route'
import { setTheme, useTheme, type Theme } from '../lib/theme'
import type { SettingField, SettingGroup, Settings } from '../lib/types'
import { useAction } from '../lib/use-action'
import { Actions, Button, Segmented, Select, Spin, Stepper, Switch, SwitchTwice, Twice, type Options } from '../parts/controls'
import { Letters, Loading, Rows, Says, Section, Setting } from '../parts/rows'

const NEW = 'customer:'
/** The same icons and short names as in Herdr's Settings window. */
const ICON: Record<string, LucideIcon> = { general: SlidersHorizontalIcon, keys: KeyboardIcon, work: SearchIcon, less: BellIcon, duty: PhoneIcon, slack: MessageSquareIcon, vpn: NetworkIcon, aws: CloudIcon, guidance: BookOpenIcon, computer: LaptopIcon, [NEW]: PlusIcon }
const SHORT: Record<string, string> = { less: 'Pages and handover', duty: 'Opsgenie and PagerDuty', computer: 'Jira and folders' }
const titleOf = (g: { id: string; title: string; customer?: boolean }) => g.customer && g.id !== NEW ? cap(g.title) : SHORT[g.id] ?? g.title
/** One value asks once more before it is saved, because it changes who is notified or what is posted in the user's name. */
const ASKS: Record<string, [string, string]> = {
  opsgenie_on: ['false', 'Click again to turn it off. Its open alerts go back first, and it notifies you about every new one'], pagerduty_on: ['false', 'Click again to turn it off. Its open incidents go back first, and it notifies you about every new one'],
  slack_post: ['on', 'Click again to turn it on. It then also writes in the internal alert threads'],
}
type Save = (values: Record<string, string>) => Promise<string | null>

/** A choice, a switch or a number: it saves at once and says so in its row. */
function useSaved(save: Save) {
  const [said, setSaid] = useState(false), [bad, setBad] = useState(''), [busy, setBusy] = useState(false), timer = useRef(0); useEffect(() => () => clearTimeout(timer.current), [])
  const run = async (values: Record<string, string>) => { setBusy(true); setBad(''); const why = await save(values); setBusy(false); if (why) { setBad(why); return false } setSaid(true); clearTimeout(timer.current); timer.current = window.setTimeout(() => setSaid(false), 2000); return true }
  return { said: said && 'Saved', bad: bad && `Not saved: ${bad}`, busy, run }
}
const isSwitch = (f: SettingField) => f.kind === 'choice' && f.options?.length === 2 && f.options.every(o => o[0] === 'true' || o[0] === 'false')
const bare = (s: string) => s.replace(/ \((?:minutes|seconds|US dollars)\)$/, '')

function Choice({ field: f, value, set, off }: { field: SettingField; value: string; set: (v: string) => void; off?: boolean }) {
  const options = (f.options ?? []) as Options, name = bare(f.label)
  return options.length > 4 || options.reduce((n, o) => n + o[1].length, 0) > 34 ? <Select name={name} value={value} set={set} options={options} off={off} className="sm:w-60!" /> : <Segmented name={name} value={value} set={set} options={options} off={off} />
}
function Quick({ field: f, save }: { field: SettingField; save: Save }) {
  const { said, bad, busy, run } = useSaved(save), [value, setValue] = useState(f.value), timer = useRef(0), open = useRef(0), asks = ASKS[f.key], [sure, setSure] = useState(false)
  useEffect(() => { if (!open.current) setValue(f.value) }, [f.value])      // not while a newer choice is on its way
  useEffect(() => { if (!sure) return; const t = setTimeout(() => setSure(false), 4000); return () => clearTimeout(t) }, [sure])
  const was = useRef(f.value); useEffect(() => { was.current = f.value }, [f.value])
  const put = (v: string, wait = 0) => { setValue(v); clearTimeout(timer.current); const n = ++open.current; timer.current = window.setTimeout(() => void run({ [f.key]: v }).then(ok => { if (n !== open.current) return; open.current = 0; if (!ok) setValue(was.current) }), wait) }
  const name = bare(f.label), row = { name, help: f.help, said: said, bad }
  if (isSwitch(f)) { const p = { name, on: value === 'true', busy, set: (on: boolean) => put(String(on)) }; return <Setting {...row}>{asks ? <SwitchTwice {...p} sure={asks[1]} asks={next => String(next) === asks[0]} /> : <Switch {...p} />}</Setting> }
  if (f.kind === 'number') return <Setting {...row}><Stepper name={name} value={Number(value) || f.low || 0} set={(n, wait) => put(String(n), wait)} low={f.low ?? 0} high={f.high ?? 999999} step={f.step} decimals={f.decimals} unit={f.unit === '$' ? undefined : f.unit} before={f.unit === '$' ? '$' : undefined} /></Setting>
  const pick = (v: string) => { if (asks?.[0] === v && !sure) { setSure(true); return } setSure(false); put(v) }
  return <Setting wide="fill" {...row} below={sure && <p role="status" className="text-small text-warn">{asks[1]}</p>}><Choice field={f} value={value} set={pick} off={busy} /></Setting>
}
/** The model of one priority and how hard it thinks, side by side, because they are chosen together. */
function Pair({ model, effort, save }: { model: SettingField; effort: SettingField; save: Save }) {
  const { said, bad, busy, run } = useSaved(save), p = model.key.split('.')[1]
  return <Setting wide="fill" name={effort.both ?? `Model and effort for ${p}`} help={effort.help} said={said} bad={bad}><Select name={`Model for ${p}`} value={model.value} set={v => void run({ [model.key]: v })} options={(model.options ?? []) as Options} off={busy} className="w-52! max-sm:w-full!" />
    <Select name={`Effort for ${p}`} value={effort.value} set={v => void run({ [effort.key]: v })} options={(effort.options ?? []) as Options} off={busy} className="w-42! max-sm:w-full!" /></Setting>
}

const slow = (f: SettingField) => f.kind === 'text' || f.kind === 'lines' || f.kind === 'map' || f.kind === 'number' && !!f.plain
function Entry({ field: f, value, set }: { field: SettingField; value: string; set: (v: string) => void }) {
  const id = 'set-' + f.key, many = f.kind === 'lines' || f.kind === 'map', note = f.help ? id + '-note' : undefined
  return <div className="px-4 py-3"><label htmlFor={id} className="block font-medium">{bare(f.label)}</label>{f.help && <p id={note} className="text-small text-muted">{f.help}</p>}
    {many ? <textarea id={id} aria-describedby={note} value={value} rows={Math.min(8, Math.max(2, value.split('\n').length))} spellCheck={false} autoCapitalize="off" onChange={e => set(e.target.value)} className="field mt-2 block py-1.5 font-mono text-small!" />
      : <input id={id} aria-describedby={note} value={value} inputMode={f.kind === 'number' ? 'numeric' : undefined} spellCheck={false} autoCapitalize="off" autoComplete="off" onChange={e => set(e.target.value)} className={cx('field mt-2', f.kind === 'number' && 'max-w-32')} />}</div>
}

const chunk = (fields: SettingField[]) => { const out: { slow: boolean; fields: SettingField[] }[] = []; for (const f of fields) { const s = slow(f), last = out.at(-1); if (last?.slow === s) last.fields.push(f); else out.push({ slow: s, fields: [f] }) } return out }
interface Props { group: SettingGroup; s: Settings; reload: () => Promise<void>; onDirty: (n: number) => void }
function Group({ group: g, s, reload, onDirty }: Props) {
  const add = g.id === NEW, [edit, setEdit] = useState<Record<string, string>>({}), [name, setName] = useState(''), [bad, setBad] = useState(''), [stale, setStale] = useState(false), all = useAction(), rev = useRef(s.rev), turn = useRef<Promise<unknown>>(Promise.resolve())
  useEffect(() => { rev.current = s.rev }, [s.rev])
  const values = Object.fromEntries(Object.entries(edit).filter(([k, v]) => v !== g.fields.find(f => f.key === k)?.value)), n = Object.keys(values).length + (name ? 1 : 0)
  useEffect(() => { onDirty(n); return () => onDirty(0) }, [n, onDirty])
  // One after the other: a number typed right after another one is then saved on top of it, not refused.
  const post = (body: object): Promise<string | null> => { const r = turn.current.then(() => send(body)); turn.current = r; return r }
  const send = async (body: object) => { try { rev.current = (await api<{ rev?: string }>('/api/settings', { rev: rev.current, group: g.id, ...body })).rev ?? rev.current; await reload(); return null } catch (e) { const why = (e as Error).message; if (/changed in the meantime/.test(why)) setStale(true); return why } }
  const quick: Save = v => post({ values: v })
  const submit = () => void all.run(async () => {
    setBad(''); const id = add ? NEW + name.trim() : g.id, why = await post({ group: id, values, add }); if (why) { setBad(why); return }
    setEdit({}); setName(''); if (add) { onDirty(0); go(to('settings', id)) }
  })
  const remove = () => void all.run(async () => { const why = await post({ remove: true }); if (why) setBad(why); else go(to('settings', 'work')) })
  const effortOf = (f: SettingField) => g.fields.find(e => e.beside === f.key), rest = g.fields.filter(f => !f.beside), quickly = (f: SettingField) => { const e = effortOf(f); return e ? <Pair key={f.key} model={f} effort={e} save={quick} /> : <Quick key={f.key} field={f} save={quick} /> }
  // A new customer is one form: nothing exists that could save itself.
  const parts = add ? [{ slow: true, fields: rest }] : chunk(rest)
  return <form noValidate className="flex min-h-0 flex-1 flex-col" onSubmit={e => { e.preventDefault(); if (n && !all.busy) submit() }}>
    <Page title={titleOf(g)}>
      {stale && <div role="alert" className="card flex flex-wrap items-center gap-3 border-warn px-4 py-3"><p className="min-w-0 flex-1 basis-52">Changed somewhere else since you opened this. Your change is not saved.</p><Button onClick={() => { setEdit({}); setBad(''); setStale(false); void reload() }}>Load the new values</Button></div>}
      {add && <Rows><Entry field={{ key: 'name', label: 'Short name', kind: 'text', help: 'Lower case letters, digits and hyphens. It cannot be changed later.', value: '' }} value={name} set={setName} /></Rows>}
      {parts.map((p, i) => <Rows key={i}>{p.fields.map(f => p.slow ? <Entry key={f.key} field={f} value={edit[f.key] ?? f.value} set={v => setEdit(o => ({ ...o, [f.key]: v }))} /> : quickly(f))}</Rows>)}
      {g.used?.[0] && <Says>{g.used[0]}</Says>}
      {g.customer && !add && <Section title="Remove"><Rows><Setting name={`Remove ${cap(g.title)}`} help="Its alerts are then investigated without any access. A copy of the settings is kept in the backup folder."><Twice kind="red" off={n > 0} busy={all.busy} sure="Click again to remove this customer" run={remove}>Remove</Twice></Setting></Rows></Section>}
    </Page>
    {(n > 0 || bad) && <div className="shrink-0 border-t bg-bg px-4 pt-3 pb-[max(.75rem,env(safe-area-inset-bottom))] sm:px-8"><div className="mx-auto max-w-[896px]">{bad && <p role="alert" className="pb-2 text-bad">Could not save. {bad}</p>}
      <Actions><p className="min-w-0 flex-1 text-muted">{n} {n === 1 ? 'change' : 'changes'} not saved</p><Button kind="bare" onClick={() => { setEdit({}); setName(''); setBad('') }}>Undo</Button><Button type="submit" kind="main" busy={all.busy} off={add && !name.trim()}>{add ? 'Add customer' : 'Save'}</Button></Actions></div></div>}
  </form>
}
const Page = ({ title, help, children }: { title: string; help?: ReactNode; children: ReactNode }) => <div className="scroll-y min-h-0 flex-1"><div className="mx-auto max-w-[960px] space-y-5 px-3 py-5 sm:px-8"><header className="space-y-0.5 max-lg:hidden"><h2 className="text-title font-semibold">{title}</h2>{help && <Says>{help}</Says>}</header>{children}</div></div>

const TOUCH = matchMedia('(pointer: coarse)').matches
const KEYS: [string[], string][] = [[['j', 'k'], 'Next and previous in the list'], [['Esc'], 'One step back'], [['/'], 'Search all alerts'], [['y', 'n', 'c'], 'Answer the open draft: yes, no, copy'], [['?'], 'This page']]
function Keyboard() {
  return <Page title="Keyboard"><Rows>{KEYS.map(([keys, text]) => <Setting key={text} name={text}>{keys.map(k => <kbd key={k} className="kbd">{k}</kbd>)}</Setting>)}</Rows></Page>
}
function Appearance({ moved }: { moved: boolean }) {
  const theme = useTheme()
  return <Page title="Appearance">
    <Rows><Setting wide name="Light or dark" help="System follows this device. It counts in this browser only."><Segmented name="Light or dark" value={theme} set={v => setTheme(v as Theme)} options={[['system', 'System'], ['light', 'Light'], ['dark', 'Dark']]} /></Setting></Rows>
    {moved && <Rows><Setting name="Settings of the agent" help="They are in Herdr on the laptop, under On-call in its Settings window. They also work there while on-call is off." /></Rows>}
  </Page>
}

/** A window over everything. On a wide screen the list of groups stands at its left; on a phone the list is one page and each group the next. */
export function SettingsWindow() {
  const route = useRoute(), narrow = useNarrow(), [s, setS] = useState<Settings | null>(null), [error, setError] = useState(''), [q, setQ] = useState(''), box = useRef<HTMLDivElement>(null), dirty = useRef(0), [warn, setWarn] = useState(false)
  const load = useCallback(async () => { try { setS(await api<Settings>('/api/settings')); setError('') } catch (e) { setError((e as Error).message) } }, [])
  useEffect(() => { void load(); const was = document.activeElement as HTMLElement | null; box.current?.focus({ preventScroll: true }); return () => was?.focus?.({ preventScroll: true }) }, [load])
  const onDirty = useCallback((n: number) => { dirty.current = n; if (!n) setWarn(false) }, [])
  useEffect(() => { if (!warn) return; const t = setTimeout(() => setWarn(false), 4000); return () => clearTimeout(t) }, [warn])
  // Text that is not saved goes only at the second try.
  const guard = (then: () => void) => { if (dirty.current && !warn) { setWarn(true); return } dirty.current = 0; setWarn(false); then() }
  const close = () => guard(() => { if (narrow && route.id) { back(); return } back() })
  useEffect(() => {
    const el = box.current; if (!el) return
    const press = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented) { const f = document.activeElement as HTMLElement | null; if (f?.matches('[data-number]')) return; /* it takes its own number back */ e.preventDefault(); if (f?.matches('input:not([type=radio]),textarea')) { f.blur(); el.focus() } else close() }
      if (e.key !== 'Tab') return
      const all = [...el.querySelectorAll<HTMLElement>('a[href],button:not([disabled]),input:not([disabled]),textarea')].filter(x => x.getClientRects().length), first = all[0], last = all.at(-1)
      if (e.shiftKey && (document.activeElement === first || document.activeElement === el)) { e.preventDefault(); last?.focus() } else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus() }
    }
    addEventListener('keydown', press, true); return () => removeEventListener('keydown', press, true)
  })
  const moved = !!s?.moved, groups = moved ? [] : s?.groups ?? [], own = groups.filter(g => !g.customer), customers = groups.filter(g => g.customer), mayAdd = !!s && !moved && !s.remote
  const at = route.id || (narrow ? '' : 'general'), group = at === NEW && s ? { id: NEW, title: 'New customer', customer: true, fields: s.blank, used: s.used } : groups.find(g => g.id === at), title = at === 'general' ? 'Appearance' : at === 'keys' ? 'Keyboard' : group ? titleOf(group) : ''
  const hit = (g: { title: string; fields?: SettingField[] }) => !q.trim() || [g.title, ...g.fields?.flatMap(f => [f.label, f.help]) ?? []].join(' ').toLowerCase().includes(q.trim().toLowerCase())
  const item = (id: string, name: string) => { const Icon = ICON[id]; return <li key={id}><a href={to('settings', id)} aria-current={at === id ? 'page' : undefined} onClick={e => { e.preventDefault(); if (id !== at) guard(() => go(to('settings', id))) }} className={cx('flex min-h-8 items-center gap-2.5 rounded-row px-2.5 py-1 max-lg:min-h-11', at === id ? 'bg-selected font-medium' : 'text-muted hover:bg-hover hover:text-fg max-lg:text-fg')}>{Icon ? <Icon aria-hidden className="size-4 shrink-0" /> : <Letters name={name} />}<span className="min-w-0 truncate">{name}</span></a></li> }
  const part = (name: string, items: ReactNode[]) => items.length > 0 && <section><h3 className="px-2.5 pt-4 pb-1 text-small text-muted">{name}</h3><ul>{items}</ul></section>
  const me = [...hit({ title: 'Appearance light or dark theme' }) ? [item('general', 'Appearance')] : [], ...!TOUCH && hit({ title: 'Keyboard shortcuts' }) ? [item('keys', 'Keyboard')] : []], mine = own.filter(hit).map(g => item(g.id, titleOf(g))), theirs = [...customers.filter(hit).map(g => item(g.id, titleOf(g))), ...mayAdd && hit({ title: 'Add a customer' }) ? [item(NEW, 'Add a customer')] : []]
  const nav = <nav aria-label="Settings" className="scroll-y flex min-h-0 shrink-0 flex-col bg-chrome p-2 max-lg:flex-1 lg:w-60 lg:border-r">
    <span className="relative shrink-0"><SearchIcon aria-hidden className="pointer-events-none absolute inset-y-0 left-2.5 my-auto size-4 text-muted" /><input type="search" aria-label="Search settings" placeholder="Search settings" value={q} onChange={e => setQ(e.target.value)} className="field pl-8" /></span>
    {part('General', me)}{part('On-call', mine)}{part('Customers', theirs)}{!s && !error && <div className="px-3 pt-3"><Loading what="the settings" /></div>}{s && !me.length && !mine.length && !theirs.length && <p className="px-3 pt-4 text-muted">No match for “{q}”</p>}
    {s?.remote && !moved && <p className="mt-auto px-3 pt-6 pb-1 text-small text-muted">Slack, folders, keys and customers can be changed on the laptop only.</p>}</nav>
  return <div className="fade-in fixed inset-0 z-40 bg-scrim lg:p-10" onPointerDown={e => { if (e.target === e.currentTarget) close() }}>
    <div ref={box} role="dialog" aria-modal="true" aria-label="Settings" data-window tabIndex={-1} className="window-in mx-auto flex h-full max-w-[1120px] flex-col overflow-hidden bg-bg outline-none lg:max-h-[860px] lg:rounded-window lg:border lg:shadow-2xl lg:shadow-black/40">
      <div className="flex min-h-0 flex-1 max-lg:flex-col">{!narrow && nav}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <header className="flex min-h-13 shrink-0 items-center gap-2 border-b px-3 pt-[env(safe-area-inset-top)] lg:pl-5"><Button kind="bare" icon aria-label="Back" className="lg:hidden" onClick={close}><ArrowLeftIcon /></Button>
        <p className="min-w-0 flex-1 truncate font-medium">{title ? <><span className="text-muted max-lg:hidden">Settings</span><span aria-hidden className="px-1.5 text-muted max-lg:hidden">›</span>{title}</> : 'Settings'}</p>
        <Button kind="bare" icon aria-label="Close" className="max-lg:hidden" onClick={close}><XIcon /></Button></header>
          {warn && <p role="alert" className="shrink-0 border-b bg-warn/12 px-4 py-2 text-warn lg:px-5">Your changes are not saved. Do it again to throw them away.</p>}
          {narrow && !at && nav}
          {at && <div key={at} className="flex min-h-0 min-w-0 flex-1 flex-col">{at === 'general' ? <Appearance moved={moved} /> : at === 'keys' ? <Keyboard /> : group && s ? <Group group={group} s={s} reload={load} onDirty={onDirty} /> : <div className="p-5 sm:px-8">{error ? <div className="space-y-3"><p role="alert">Could not load the settings. {error}</p><Button onClick={() => void load()}>Try again</Button></div> : s ? <p className="text-muted">This setting is not here.</p> : <span className="text-muted"><Spin className="inline" /> Loading the settings…</span>}</div>}</div>}</div>
      </div>
    </div>
  </div>
}
