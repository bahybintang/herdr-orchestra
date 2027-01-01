import { toast } from 'sonner'
import { api } from './api'
import { to } from './route'
import type { Remote } from './types'

/** Starts an agent on the laptop. Its link exists only after some seconds, so the news waits for it. */
export async function startSession(body: { text: string; folder?: string; alert?: string }) {
  const { id, queued } = await api<{ id: string; queued?: boolean }>('/api/agent', body, 100)
  if (queued) { toast('The agent is queued. It starts by itself when another one is done.'); return }
  void (async () => {
    for (let i = 0; i < 8; i++) {
      await new Promise(f => setTimeout(f, 2000))
      const x = (await api<Remote>('/api/remote').catch(() => null))?.agents.find(a => a.id === id), link = x?.link
      if (x?.linked === false) break
      if (link) { toast.success('The agent is ready.', { duration: 20000, action: { label: 'Open in Claude', onClick: () => { window.open(link, '_blank', 'noopener') } } }); return }
    }
    toast('The agent runs, but it has no link yet.', { action: { label: 'Show agents', onClick: () => { location.hash = to('agents') } } })
  })()
}
