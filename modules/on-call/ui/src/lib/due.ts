import { isOpen } from './alerts'
import type { AgentState, AlertRow } from './types'

/** The agent counts from its acknowledgement, not from the alert. */
export const began = (a: AlertRow) => a.acked ?? a.created
export const deadline = (a: AlertRow, limits: AgentState['limits']) => { const m = limits.deadline_minutes?.[a.priority]; return m ? began(a) + m * 60 : null }
/** P1 and P2 page at the deadline. A P3 ends as unsure. */
export const pages = (a: AlertRow) => a.priority !== 'P3'

export interface Due { alert: AlertRow; at: number }
/** What still runs towards its deadline, soonest first. A joined alert has none: the agent times only the one it joined. */
export const dues = (s: AgentState): Due[] => s.active.filter(a => isOpen(a) && !a.lead && !a.paged && !a.verdict)
  .flatMap(alert => { const at = deadline(alert, s.limits); return at ? [{ alert, at }] : [] }).sort((a, b) => a.at - b.at)
