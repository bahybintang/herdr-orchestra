import { CheckIcon, ExternalLinkIcon } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useAgent } from '../lib/agent'
import { answer, standing, undo, useAnswers } from '../lib/answers'
import { problem, splitPage, statusOf, wordsFor } from '../lib/drafts'
import { ago } from '../lib/time'
import type { Draft } from '../lib/types'
import { Code, CopyButton, splitCommand } from '../parts/command'
import { Actions, Button, Hours, Spin, Twice } from '../parts/controls'
import { Prose } from '../parts/prose'
import { Card, Tag } from '../parts/rows'

const Line = ({ word, text }: { word: string; text: string }) => <p className="max-w-[72ch] [overflow-wrap:anywhere]"><span className="font-medium">{word}: </span>{text}</p>
function Text({ draft: d }: { draft: Draft }) {
  if (d.kind === 'command') { const c = splitCommand(d.text); return <div className="space-y-2.5">{c.why && <Line word="Why" text={c.why} />}<Code>{c.code}</Code>{c.then && <Line word="Then" text={c.then} />}</div> }
  const [page, text] = splitPage(d)
  return <div className="space-y-2 rounded-control border bg-code px-3 py-2.5">{page && <p className="text-small [overflow-wrap:anywhere]"><span className="text-muted">Page: </span><span className="font-mono">{page}</span></p>}<Prose text={text} utc={d.kind !== 'close_alert' && d.kind !== 'mute'} /></div>
}

/** One draft with its question and answers. `keys`: y, n and c answer it from anywhere on the page. `lead`: its yes is the blue button; a page has one. */
export function DraftCard({ draft, keys, lead }: { draft: Draft; keys?: boolean; lead?: boolean }) {
  const { state, refresh } = useAgent(), { answers, errors } = useAnswers(), root = useRef<HTMLElement>(null)
  const live = state?.outbox.find(o => o.n === draft.n), d = live ? { ...draft, ...live } : draft
  const at = standing(d, live ? state!.now : 0), said = answers.get(d.n), lost = errors.get(d.n), failed = at === 'open' && (d.status === 'failed' || !!lost)
  const slack = d.kind === 'internal_thread' || d.kind === 'shift_summary', mayPost = !slack || state?.slack_post === 'on' || state?.slack_post === 'dm_only' && d.kind === 'shift_summary'
  const w = wordsFor(d), cmd = d.kind === 'command', carry = !w.sure || !mayPost, usual = parseInt(d.goes ?? '', 10) || 24, [hours, setHours] = useState<number | null>(usual), mute = d.kind === 'mute', decide = (yes: boolean) => { answer(d, yes, refresh, mute && hours ? { hours } : {}) }

  useEffect(() => {
    if (!keys || at !== 'open') return
    const press = (e: KeyboardEvent) => {
      if (e.repeat || e.metaKey || e.ctrlKey || e.altKey || (e.target as Element).closest?.('input,textarea,select,[role=listbox],[role=dialog]')) return
      const b = ['y', 'n', 'c'].includes(e.key) && root.current?.querySelector<HTMLElement>(`[aria-keyshortcuts=${e.key}]`)
      if (b) { e.preventDefault(); b.focus(); b.click() }
    }
    addEventListener('keydown', press); return () => removeEventListener('keydown', press)
  }, [keys, at])

  const post = d.status === 'posted' || d.status === 'done' ? d.links?.match(/https:\/\/[^\s"\\]+/)?.[0] : null
  let foot: ReactNode
  if (at === 'open') {
    const copy = d.kind !== 'knowledge' && <CopyButton key="c" text={cmd ? splitCommand(d.text).code : d.text} kind={!carry ? 'bare' : lead ? 'main' : 'line'} aria-keyshortcuts="c">{cmd ? 'Copy command' : 'Copy'}</CopyButton>
    const yes = mayPost && <Twice key="y" kind={!carry && lead ? 'main' : 'line'} aria-keyshortcuts="y" ask={!!w.sure} sure={w.sure ?? ''} off={mute && !hours} run={() => decide(true)}>{failed && w.sure ? 'Try again' : mute ? `Mute${hours ? ` for ${hours} h` : ''}` : w.yes}</Twice>
    const no = <Button key="n" kind={carry || !lead ? 'bare' : 'line'} aria-keyshortcuts="n" onClick={() => decide(false)}>{mayPost ? w.no : 'Remove from the list'}</Button>
    foot = <Actions>{carry ? [copy, yes, no] : [yes, no, copy]}</Actions>
  } else if (at === 'busy') foot = <p role="status" className="flex items-center gap-2 text-muted"><Spin />{statusOf(d)}…</p>
  else if (at === 'answered') foot = <p role="status" className="flex min-h-8 flex-wrap items-center gap-3 text-muted">{said?.said}{said?.phase === 'pending' && <Button onClick={() => undo(d.n)}>Undo</Button>}</p>
  else foot = <p className="flex items-center gap-1.5 text-muted">{d.status !== 'dismissed' && <CheckIcon aria-hidden className="size-4 text-ok" />}{post ? <a href={post} target="_blank" rel="noreferrer" className="link inline-flex items-center gap-1">{statusOf(d)}<ExternalLinkIcon aria-hidden className="size-3.5" /></a> : statusOf(d)}</p>

  return <Card><article ref={root} aria-label={w.ask} className="space-y-3 p-4">
    <header className="space-y-0.5"><h3 className="flex flex-wrap items-center gap-2 font-semibold">{w.ask}{!!d.changes && <Tag tone="bad">Changes production</Tag>}{failed && <Tag tone="bad">Did not work</Tag>}</h3>
      {at === 'open' && <p className="max-w-[72ch] text-small text-muted">{mayPost ? w.hint : 'The agent may not post this to Slack. Copy the text and post it yourself, then remove it here.'}{d.kind === 'handover' ? ` Written ${ago(d.ts)}.` : ''}</p>}</header>
    <Text draft={d} />
    {failed && <div role="alert" className="text-small text-bad"><Prose text={lost ?? problem(d.detail)} /></div>}
    {mute && at === 'open' && <Hours value={hours} set={setHours} usual={usual} />}
    {foot}
  </article></Card>
}
