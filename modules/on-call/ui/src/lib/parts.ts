import type { AgentState, Parts } from './types'

// An agent from before `parts` had all of them.
const ALL: Parts = { vpn: true, aws: true, phone: true, screen: true, agents: true, restart: true, slack: true }
export const partsOf = (s: AgentState | null): Parts => ({ ...ALL, ...s?.parts })
export const LAPTOP = ['127.0.0.1', 'localhost'].includes(location.hostname)

export interface Link { id: 'vpn' | 'aws' | 'phone' | 'screen' | 'restart'; name: string }
/** The parts of Connections that exist here. A phone cannot restart the agent, so it does not get that one. */
export const linksOf = (s: AgentState | null): Link[] => {
  const p = partsOf(s)
  return ([['vpn', 'VPN', p.vpn], ['aws', 'AWS login', p.aws], ['phone', 'Phone access', p.phone], ['screen', 'Screen', p.screen], ['restart', 'Restart', p.restart && LAPTOP]] as const).filter(x => x[2]).map(([id, name]) => ({ id, name }))
}
/** Problems that stand at a connection, by the name the agent gives them. */
export const HEALTH: Partial<Record<Link['id'], string[]>> = { vpn: ['VPN', 'VPN client', 'VPN restore'], aws: ['AWS login'], phone: ['Phone access'] }
export const sick = (s: AgentState, id: Link['id']) => HEALTH[id]?.map(k => s.health[k]).find(Boolean)
