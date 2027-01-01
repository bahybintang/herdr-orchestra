import type { ReactNode } from 'react'
import { partsOf, sick } from '../lib/parts'
import { to } from '../lib/route'
import { at } from '../lib/time'
import type { AgentState, Sso, Vpn } from '../lib/types'
import { usePoll } from '../lib/use-poll'
import { Setting } from '../parts/rows'

/** What is wrong stands in full on the page behind the row. */
const NEEDS = 'Needs you'
const STEP: Record<string, string> = { Connecting: 'Connecting', WaitingForIdentity: 'Logging in' }
/** One row for each connection with its state: in the on-call block of a wide screen, and as the first page of Connections on a phone, whose list has `only` the ones that need you. */
export function ConnectionRows({ state: s, tight, more, only }: { state: AgentState; tight?: boolean; more?: ReactNode; only?: 'ill' }) {
  const has = partsOf(s), ill = (id: 'vpn' | 'aws' | 'phone') => !!sick(s, id), show = (id: 'vpn' | 'aws' | 'phone') => has[id] && (!only || ill(id)), p = { vpn: show('vpn'), aws: show('aws'), phone: show('phone') }, { data: vpn } = usePoll<Vpn>('/api/vpn', 30000, p.vpn), { data: sso } = usePoll<Sso>('/api/sso', 30000, p.aws)
  const up = vpn?.profiles.filter(x => x.status !== 'Disconnected' && x.status !== 'Disconnecting') ?? []
  const value = (text: string | undefined, warn = false) => text && <span className={`max-w-44 truncate text-small ${warn ? 'text-warn' : 'text-muted'}`}>{text}</span>
  return <>
    {p.aws && <Setting tight={tight} name="AWS login" href={to('connections', 'aws')}>{value(!sso ? undefined : sso.busy ? 'Signing in' : sso.window ? 'Finish the sign-in' : sso.signed_out ? 'Signed out' : ill('aws') ? NEEDS : sso.until ? `Until ${at(sso.until)}` : 'Not signed in', !!sso && !sso.busy && (!sso.until || ill('aws')))}</Setting>}
    {p.vpn && <Setting tight={tight} name="VPN" href={to('connections', 'vpn')}>{value(!vpn ? undefined : ill('vpn') ? NEEDS : (up.map(x => x.status === 'Connected' ? x.name : `${x.name}, ${(STEP[x.status] ?? x.status).toLowerCase()}`).join(', ') || 'None connected') + (s.hold_vpn ? ', on hold' : ''), ill('vpn'))}</Setting>}
    {p.phone && <Setting tight={tight} name="Phone access" href={to('connections', 'phone')}>{value(!s.phone_access ? 'Off' : ill('phone') ? NEEDS : s.exposed ? 'On' : 'Not reachable', !!s.phone_access && (!s.exposed || ill('phone')))}</Setting>}
    {more}
  </>
}
