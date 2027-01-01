import type { AgentState } from './types'

/** The alert tools that are switched on, in words. They come with every state; until the first one it is what was always true. */
export const tools = { who: 'Opsgenie', usual: 'Opsgenie notifies you as usual', many: false }
export function readTools(s: AgentState) {
  if (s.who && s.usual) Object.assign(tools, { who: s.who, usual: s.usual, many: s.who.includes(' and ') })
}
