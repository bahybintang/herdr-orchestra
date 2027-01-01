import { api } from '../lib/api'
import { to } from '../lib/route'
import { ago } from '../lib/time'
import type { Session, Tone } from '../lib/types'
import { useAction } from '../lib/use-action'
import { Out, Twice } from '../parts/controls'
import { Setting, Tag } from '../parts/rows'

const STATE: Record<Session['state'], [string, Tone]> = { queued: ['Queued', 'muted'], works: ['Working', 'warn'], asks: ['It asks you something', 'purple'], waits: ['Waiting for you', 'purple'], done: ['Done', 'ok'], ended: ['Ended', 'muted'], unknown: ['State unknown', 'muted'] }
export const short = (p: string) => p.replace(/^\/(?:Users|home)\/[^/]+/, '~')

export function Started({ x, reload, here }: { x: Session; reload: () => Promise<void>; here?: boolean }) {
  const { busy, run } = useAction(), [word, tone] = STATE[x.state], over = x.state === 'ended', done = x.state === 'done'
  const note = x.state === 'queued' ? 'It starts by itself when another agent is done.' : x.linked === false && !over ? 'Open it in Herdr. It has no link, because Remote Control is off.' : !x.link && !over && x.state !== 'unknown' ? 'Waiting for its link.' : ''
  return <Setting wide name={<>{x.name}<Tag tone={tone}>{word}</Tag></>} help={<><span className="line-clamp-2">{x.last}</span>{note && <span className="block">{note}</span>}<span className="block">{x.task ? `Task ${x.id} in Herdr${x.customer ? `, ${x.customer}` : ''}. ` : ''}Started {ago(x.ts)} in {short(x.folder)}</span></>}>
    {!over && <>{x.alert && !here && <a className="btn btn-bare" href={to('alert', x.alert)}>Show the alert</a>}{x.link && <Out href={x.link}>Open in Claude</Out>}
      <Twice kind={done ? 'line' : 'red'} busy={busy} ask={!done} sure="Click again to stop it. What it has not saved is lost" run={() => void run(() => api('/api/agent/stop', { id: x.id }), done ? 'The agent is closed.' : 'The agent has stopped.').then(reload)}>{done ? 'Close' : 'Stop'}</Twice></>}</Setting>
}
