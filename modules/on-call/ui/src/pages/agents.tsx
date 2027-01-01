import { ArrowUpIcon, FolderIcon } from 'lucide-react'
import { useState } from 'react'
import { startSession } from '../lib/session'
import type { Remote } from '../lib/types'
import { useAction } from '../lib/use-action'
import { usePoll } from '../lib/use-poll'
import { Grow } from '../item/ask'
import { short, Started } from './started'
import { Button, Select } from '../parts/controls'
import { Body, Head, Loading, Rows, Says, Section } from '../parts/rows'

/** Work for a Claude agent on the laptop. The field stands first, as on the start page of T3 Code. */
export function AgentsPage() {
  const { data: r, error, load } = usePoll<Remote>('/api/remote', 5000), [text, setText] = useState(''), [folder, setFolder] = useState(''), go = useAction()
  const folders = r?.folders ?? [], where = folders.includes(folder) ? folder : folders[0] ?? '', none = r && (r.problem ?? (folders.length ? null : 'Claude trusts no folder on this computer yet. Run Claude once in the folder that you want to use.'))
  const start = () => { if (text.trim() && where) void go.run(() => startSession({ text, folder: where }), 'Starting the agent.').then(ok => { if (ok) { setText(''); void load() } }) }
  return <><Head><h1 className="font-medium">Agents</h1></Head><Body>
    {!r ? error ? <p role="alert" className="text-bad">Could not read the agents. {error}</p> : <Loading what="the agents" /> : <>
      <Section title="New agent">{none ? <p className="text-muted">{none}</p> : <><form className="card focus-within:border-accent" onSubmit={e => { e.preventDefault(); start() }}>
        <Grow value={text} set={setText} send={start} rows={3} maxLength={12000} aria-label="What must it do?" placeholder="What must it do?" />
        <div className="flex items-center gap-2 px-2 pb-2"><FolderIcon aria-hidden className="ml-1 size-4 shrink-0 text-muted" /><div className="min-w-0 flex-1"><Select name="Folder" value={where} set={setFolder} options={folders.map(f => [f, short(f)] as const)} className="w-auto! max-w-full" /></div>
          <Button type="submit" kind="main" busy={go.busy} off={!text.trim()}>Start<ArrowUpIcon /></Button></div></form>
        <Says>A task in Herdr on this laptop, with your own Claude settings and permissions. You go on with it there or in the Claude app.</Says></>}</Section>
      {r.agents.length > 0 && <Section title="Started from this page"><Rows>{r.agents.map(x => <Started key={x.id} x={x} reload={load} />)}</Rows></Section>}</>}
  </Body></>
}
