import { ArrowUpIcon, SquareIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useAgent } from '../lib/agent'
import { api } from '../lib/api'
import { cx } from '../lib/cx'
import { partsOf } from '../lib/parts'
import { startSession } from '../lib/session'
import { when } from '../lib/time'
import type { AlertFull, LogEntry } from '../lib/types'
import { useAction } from '../lib/use-action'
import { Button, NoteSlot, Spin, Twice } from '../parts/controls'
import { Prose } from '../parts/prose'

/** What was asked after the investigation, and the answers. */
export function Talk({ entries }: { entries: LogEntry[] }) {
  const talk = entries.filter(e => e.kind === 'ask' || e.kind === 'answer')
  return talk.length > 0 && <section className="space-y-3"><h3 className="font-semibold">Your questions</h3><ol className="space-y-3">{talk.map(e => <li key={e.n} className={e.kind === 'ask' ? 'ml-auto w-fit max-w-[85%] rounded-card bg-selected px-3 py-2' : ''}><p className="text-small text-muted">{e.kind === 'ask' ? 'You asked' : 'Answer'}, {when(e.ts)}</p><Prose text={e.text} /></li>)}</ol></section>
}

/** A field that grows with its text. Enter starts a new line, and with Ctrl or Command it sends. */
export function Grow({ value, set, send, ...p }: { value: string; set: (v: string) => void; send: () => void } & Omit<React.ComponentProps<'textarea'>, 'value' | 'onChange'>) {
  const box = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { const el = box.current; if (!el) return; el.style.height = 'auto'; el.style.height = Math.min(el.scrollHeight, 220) + 'px' }, [value])
  return <textarea ref={box} {...p} value={value} onChange={e => set(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send() } }} className="block w-full resize-none bg-transparent px-3 pt-2.5 pb-1 text-body outline-none pointer-coarse:text-[16px]" />
}

/** The one place to go on with a finished alert, below its text. */
export function Ask({ alert: a }: { alert: AlertFull }) {
  const { state } = useAgent(), [text, setText] = useState(''), [note, setNote] = useState<string | null>(null), go = useAction(), full = useAction(), stop = useAction(), busy = go.busy || full.busy
  const ask = () => { if (text.trim()) void go.run(() => api('/api/continue', { id: a.id, text }), 'The investigator works on it.').then(ok => { if (ok) setText('') }) }
  if (a.follow) return <div role="status" className="flex items-center gap-3"><Spin /><span className="min-w-0 flex-1">The investigator works on your question.</span><Button busy={stop.busy} onClick={() => void stop.run(() => api('/api/kill', { id: a.id }), 'The question is stopped.')}><SquareIcon />Stop</Button></div>
  return <NoteSlot value={setNote}><form className="card focus-within:border-accent" onSubmit={e => { e.preventDefault(); ask() }}>
    <Grow value={text} set={setText} send={ask} rows={1} maxLength={4000} aria-label="Ask the investigator to check more" placeholder="Ask the investigator to check more" />
    <div className="flex items-center gap-2 px-2 pb-2"><p role="status" className={cx('min-w-0 flex-1 px-1 text-small', note ? 'text-warn' : 'text-muted')}>{note ?? 'It only reads, and never pages you.'}</p>
      {partsOf(state).agents && <Twice kind="bare" sure="Click again: a task on your laptop, with your own permissions" title="A task on your laptop with your own permissions, with this alert and your text" busy={full.busy} off={busy} run={() => void full.run(() => startSession({ text, alert: a.id }), 'Starting an agent.').then(ok => { if (ok) setText('') })}>Start an agent</Twice>}
      <Button type="submit" kind="main" icon aria-label="Ask" busy={go.busy} off={busy || !text.trim()}><ArrowUpIcon /></Button></div>
  </form></NoteSlot>
}
