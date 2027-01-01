import { ExternalLinkIcon } from 'lucide-react'
import { useState } from 'react'
import { useAgent } from '../lib/agent'
import { isOpen, plural } from '../lib/alerts'
import { api } from '../lib/api'
import { LAPTOP, linksOf, sick } from '../lib/parts'
import { to, useNarrow } from '../lib/route'
import { ConnectionRows } from './connection-rows'
import { at, when } from '../lib/time'
import type { AgentState, Remote, Sso, Vpn, VpnProfile } from '../lib/types'
import { useAction } from '../lib/use-action'
import { usePoll } from '../lib/use-poll'
import { CopyButton } from '../parts/command'
import { Button, Out, Switch, SwitchTwice, Twice } from '../parts/controls'
import { Body, Head, Loading, Rows, Says, Section, Setting, Tabs } from '../parts/rows'

const list = (x: string[]) => x.join(' and '), stop = (s: string) => s.replace(/\.?$/, '.')
const Failed = ({ what, why }: { what: string; why: string }) => <p role="alert" className="text-bad">Could not read {what}. {why}</p>

const STATUS: Record<string, string> = { Connected: 'Connected', Disconnected: 'Not connected', WaitingForIdentity: 'Logging in', Connecting: 'Connecting', Disconnecting: 'Disconnecting' }
/** Asks for the switch and waits for its result: a login can take a minute. */
async function change(profile: string, on: boolean, force: boolean) {
  const { id } = await api<{ id: string }>('/api/vpn', { profile, on, force })
  for (let i = 0; i < 110; i++) {
    await new Promise(f => setTimeout(f, 2000))
    const r = (await api<Vpn>('/api/vpn').catch(() => null))?.result
    if (r?.id !== id) continue
    if (r.status !== (on ? 'connected' : 'disconnected')) throw new Error(`${profile}: ${r.detail || r.status}`)
    return
  }
  throw new Error(`${profile} did not answer. Look at its state here before you try again.`)
}
function Profile({ p, busy, reload }: { p: VpnProfile; busy: string | null; reload: () => Promise<void> }) {
  const go = useAction(), up = p.status === 'Connected', works = go.busy || busy === p.name, all = [p.takes.length && `disconnects ${list(p.takes)}`, p.drops.length && `#${list(p.drops)} ${p.drops.length === 1 ? 'loses its' : 'lose their'} VPN`].filter(Boolean).join(', and ')
  return <Setting name={p.name} help={works ? STATUS[p.status] === 'Logging in' ? 'Logging in' : up ? 'Disconnecting' : 'Connecting' : up ? p.drops.length ? `Connected, used by #${list(p.drops)}` : 'Connected' : p.takes.length ? `Not connected. If you connect it: it ${all}` : STATUS[p.status] ?? p.status} tone={up && !works ? 'ok' : 'muted'}>
    <Twice aria-label={`${up ? 'Disconnect' : 'Connect'} ${p.name}`} busy={works} off={!!busy} ask={!!p.drops.length} sure={`Click again: #${list(p.drops)} ${p.drops.length === 1 ? 'loses its' : 'lose their'} VPN`}
      run={() => void go.run(() => change(p.name, !up, !!p.drops.length), up ? `${p.name} is disconnected.` : `${p.name} is connected.`).then(reload)}>{up ? 'Disconnect' : 'Connect'}</Twice></Setting>
}
function VpnPart({ state: s }: { state: AgentState }) {
  const { data: v, error, load } = usePoll<Vpn>('/api/vpn', 3000), hold = useAction(), why = sick(s, 'vpn')
  return <><Section quiet title="VPN"><Rows>{why && <Setting name="Needs you" tone="warn" help={`${stop(why)} Connect it in AWS VPN Client if an investigation needs it.`} />}
    <Setting name="Let the agent switch VPNs" help={s.hold_vpn ? 'Off. Investigations go on without a VPN that is not connected.' : 'It connects the one it needs and puts yours back afterwards.'}>
      <Switch name="Let the agent switch VPNs" on={!s.hold_vpn} busy={hold.busy} set={on => void hold.run(() => api('/api/hold', { on: !on }))} /></Setting></Rows></Section>
    <Section title="Profiles">{error || v?.error ? <Failed what="the VPNs" why={error || v!.error!} /> : !v ? <Loading what="the VPNs" /> : v.profiles.length ? <Rows>{v.profiles.map(p => <Profile key={p.name} p={p} busy={v.busy ?? null} reload={load} />)}</Rows> : <p className="text-muted">No customer has a VPN profile yet. Add one under Settings, Customers.</p>}
      <Says>A VPN that you connect here is watched for 10 minutes, and disconnected again when its login fails.</Says></Section></>
}

function AwsPart({ state: s }: { state: AgentState }) {
  const { data: v, error, load } = usePoll<Sso>('/api/sso', 2000), go = useAction()
  if (error) return <Failed what="the AWS login" why={error} />
  if (!v) return <Loading what="the AWS login" />
  if (!v.available) return <p className="text-muted [overflow-wrap:anywhere]">{stop(v.why ?? 'The agent has no AWS login')}</p>
  const off = go.busy || v.busy, send = (body: object, done?: string) => void go.run(() => api('/api/sso', body), done).then(load), extra = s.health['AWS login'] && !v.problem ? stop(s.health['AWS login']) : ''
  const [name, help, tone] = v.busy ? ['Signing in', 'This usually takes about 10 seconds.', 'muted'] as const : v.window ? ['Finish the sign-in', LAPTOP ? 'Sign in there, then press “I am signed in”. Closing only the window is not enough.' : 'The sign-in window is open on the laptop. Finish it there.', 'warn'] as const
    : v.problem ? [v.until ? `Signed in until ${at(v.until)}, not renewed` : v.signed_out ? 'Signed out' : 'Not signed in', `${stop(v.problem.replace(/ Do that under AWS login, on the laptop\.?$/, ''))}${v.signed_out ? ' The agent does not try again until you sign in.' : v.auto ? ' The agent tries again by itself.' : ''}`, 'warn'] as const
      : v.until ? [`Signed in to ${v.session}`, `Until ${at(v.until)}.${v.renewed ? ` Last renewed ${when(v.renewed)}.` : ''}`, 'muted'] as const : ['Not signed in', v.auto ? 'The agent signs in shortly.' : 'Investigations cannot read AWS until you sign in.', 'warn'] as const
  return <Section quiet title="AWS login"><Rows>
    <Setting wide name={name} tone={tone} help={[help, extra].filter(Boolean).join(' ')}>{v.window ? LAPTOP && <><Button off={off} onClick={() => send({ do: 'window' })}>Open it again</Button><Button kind="main" busy={off} onClick={() => send({ do: 'done' })}>I am signed in</Button></> : !v.signed_out && <Button busy={off} onClick={() => send({ do: 'login' })}>{v.until ? 'Renew now' : 'Sign in now'}</Button>}</Setting>
    <Setting name="Renew it automatically" help="In a hidden Chrome, on and off duty."><Switch name="Renew it automatically" on={v.auto} busy={go.busy} set={on => send({ do: 'auto', on })} /></Setting>
    {!v.window && <Setting wide name="Sign in to that Chrome" help={LAPTOP ? 'Needed once, and again when the sign-in page asks for you. Do not let it save your password.' : 'Needed once, and again when the sign-in page asks for you. You can do this on the laptop only.'}>{LAPTOP && <Button kind={v.signed_out ? 'main' : 'line'} off={off} onClick={() => send({ do: 'window' })}>Sign in</Button>}</Setting>}
  </Rows><Says>Investigators read AWS with this login.</Says></Section>
}

interface Access { url: string; password: string; phones?: string[] }
function Phone({ p, reload }: { p: Remote['phones'][number]; reload: () => Promise<void> }) {
  const { busy, run } = useAction()
  return <Setting name={p.name} help={p.on ? 'Opens it without a password' : 'Needs the password'}><SwitchTwice name={`${p.name} opens it without a password`} on={p.on} busy={busy} asks={on => on} sure="Click again: it then opens the page without a password" set={on => void run(() => api('/api/phone', { id: p.id, on })).then(reload)} /></Setting>
}
function PhonePart({ state: s }: { state: AgentState }) {
  const go = useAction(), { data: r, load } = usePoll<Remote>('/api/remote', 5000, LAPTOP), [shown, setShown] = useState<Access | null>(null), on = !!s.phone_access, phones = r?.phones ?? []
  const open = (to: boolean) => void go.run(async () => { const a = await api<Partial<Access>>('/api/expose', { on: to }); setShown(a.url && a.password ? a as Access : null) }), url = `http://${s.exposed}:${location.port || 80}`
  return <><Section quiet title="Phone access"><Rows>
    <Setting name={on ? s.exposed ? 'Phone access is on' : 'Phone access is on, but not reachable now' : 'Phone access is off'} tone={on && !s.exposed ? 'warn' : 'muted'} help={on ? s.exposed ? url : 'Turn on Tailscale on the laptop. It opens again by itself.' : 'No other device can open this page.'}>
      {LAPTOP ? <SwitchTwice name="Phone access" on={on} busy={go.busy} asks={next => next} sure="Click again to open it. Your devices on Tailscale can then reach this page" set={open} /> : <span className="text-small text-muted">Change it on the laptop</span>}</Setting>
    {LAPTOP && on && s.exposed && <Setting name="Password for other devices" help={shown ? 'It is shown once, here. The old one does not work any more.' : 'It is shown once. A new one replaces the old one.'} below={shown && <dl className="grid gap-2 rounded-control border bg-code p-3">{([['Address', shown.url], ['Password', shown.password]] as const).map(([k, v]) => <div key={k} className="flex items-center gap-3"><dt className="w-18 shrink-0 text-small text-muted">{k}</dt><dd className="min-w-0 flex-1 font-mono select-all [overflow-wrap:anywhere]">{v}</dd><CopyButton text={v} aria-label={`Copy the ${k.toLowerCase()}`}>Copy</CopyButton></div>)}</dl>}>
      {shown ? <Button onClick={() => setShown(null)}>Hide</Button> : <Button busy={go.busy} onClick={() => open(true)}>New password</Button>}</Setting>}
  </Rows><Says>Open this page on your phone, over Tailscale. It stays on until you turn it off, also after a restart.{LAPTOP && ' While it is on, the Mac stays awake: keep the lid open and the power connected.'}</Says></Section>
    {LAPTOP && phones.length > 0 && <Section title="Your phones"><Rows>{phones.map(p => <Phone key={p.id} p={p} reload={load} />)}</Rows></Section>}</>
}

function ScreenPart() {
  const { data: r, error, load } = usePoll<Remote>('/api/remote', 5000), go = useAction()
  if (error) return <Failed what="the screen sharing" why={error} />
  if (!r) return <Loading what="the screen sharing" />
  const { on, url } = r.screen
  return <Section quiet title="Screen"><Rows><Setting name="This Mac’s screen, with TailRemote" tone={on === null ? 'warn' : 'muted'} help={on === null ? 'TailRemote does not answer.' : on ? 'Shared now, only with your own Tailscale devices.' : 'Shows this screen in a browser, only to your own Tailscale devices.'}>
    <SwitchTwice name="Share this screen" on={!!on} busy={go.busy} asks={next => next} sure="Click again to share it. Your Tailscale devices can then use this Mac" set={next => void go.run(() => api('/api/screen', { on: next })).then(load)} /></Setting>
    {on && url && <Setting name="Open the screen" help="In a new tab"><Out href={url}>Open<ExternalLinkIcon aria-hidden /></Out></Setting>}</Rows></Section>
}

function RestartPart({ state: s }: { state: AgentState }) {
  const go = useAction(), n = s.active.filter(isOpen).length
  return <Section quiet title="Restart"><Rows><Setting name="Restart the agent" help="Takes a few seconds. Open investigations start again."><Twice busy={go.busy} sure={n ? `Click again: ${plural(n, 'investigation')} ${n === 1 ? 'starts' : 'start'} again` : 'Click again to restart it'} run={() => void go.run(() => api('/api/restart', {}), 'The agent restarts.')}>Restart</Twice></Setting></Rows></Section>
}

/** On a wide screen the parts are tabs. A phone shows them as a list with their states first, as Settings does. */
export function ConnectionsPage({ id }: { id: string }) {
  const { state: s } = useAgent(), narrow = useNarrow(), links = linksOf(s), one = links.find(l => l.id === id), here = one ?? (narrow && links.length > 1 ? undefined : links[0]), at = here?.id
  const head = <Head><h1 className="font-medium">{narrow && one ? one.name : 'Connections'}</h1></Head>
  if (!s) return <>{head}<Body><Loading what="the connections" /></Body></>
  if (narrow && !here && links.length) return <>{head}<Body><Rows><ConnectionRows state={s} more={links.filter(l => l.id === 'screen' || l.id === 'restart').map(l => <Setting key={l.id} name={l.name} href={to('connections', l.id)} />)} /></Rows></Body></>
  return <>{head}{!narrow && links.length > 1 && <Tabs name="Connections" at={at ?? ''} tabs={links.map(l => ({ id: l.id, name: l.name, href: to('connections', l.id), dot: !!sick(s, l.id) }))} />}
    <Body key={at}>{at === 'vpn' ? <VpnPart state={s} /> : at === 'aws' ? <AwsPart state={s} /> : at === 'phone' ? <PhonePart state={s} /> : at === 'screen' ? <ScreenPart /> : at === 'restart' ? <RestartPart state={s} /> : <p className="text-muted">Nothing is connected on this computer.</p>}</Body></>
}
