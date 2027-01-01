import { Fragment, type ReactNode } from 'react'
import { localTimes } from '../lib/time'
import { cx } from '../lib/cx'

function inline(text: string): ReactNode[] {
  return text.split(/(`[^`\n]+`|\*\*[^\n]+?\*\*|\[[^\]\n]+\]\(https?:\/\/[^\s()]+\)|https?:\/\/[^\s<>()]+[^\s<>().,;:])/).map((p, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{p}</Fragment>
    if (p[0] === '`') return <code key={i} className="rounded-tag bg-selected px-1 font-mono text-[.92em] [overflow-wrap:anywhere]">{p.slice(1, -1)}</code>
    if (p[0] === '*') return <strong key={i} className="font-semibold">{inline(p.slice(2, -2))}</strong>
    const m = p.match(/^\[(.+)\]\((.+)\)$/), url = m ? m[2] : p       // only http and https reach this line
    return <a key={i} href={url} target="_blank" rel="noreferrer" className="link [overflow-wrap:anywhere]">{m ? m[1] : p}</a>
  })
}

/** The agent's text as React nodes: bold, code, links and bullets, nothing else. `utc` keeps the times as written, for text that gets sent. */
export function Prose({ text, utc, className }: { text: string; utc?: boolean; className?: string }) {
  const blocks: ReactNode[] = [], lines = (utc ? text : localTimes(text)).split('\n'); let items: string[] = []
  const flush = () => { if (items.length) { const list = items; blocks.push(<ul key={blocks.length} className="list-disc space-y-1 pl-5 marker:text-muted">{list.map((x, i) => <li key={i}>{inline(x)}</li>)}</ul>); items = [] } }
  for (const l of lines) { const b = l.match(/^\s*[-*•] +(.*)$/); if (b) items.push(b[1]); else { flush(); if (l.trim()) blocks.push(<p key={blocks.length}>{inline(l)}</p>) } }
  flush()
  return <div className={cx('max-w-[72ch] space-y-1.5 [overflow-wrap:anywhere]', className)}>{blocks}</div>
}
