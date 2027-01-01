import { CheckIcon, CopyIcon } from 'lucide-react'
import { useState } from 'react'
import { copyText, useAction } from '../lib/use-action'
import { Button, type ButtonProps } from './controls'

/** "# Why:" and "# Then:" lines are for the reader, the rest is for the shell. */
export function splitCommand(text: string) {
  const pick = (k: string) => text.match(new RegExp(`^# ${k}: *(.+)$`, 'm'))?.[1]
  return { why: pick('Why'), then: pick('Then'), code: text.replace(/^# (Why|Then):.*\n?/gm, '').trim() }
}
export function CopyButton({ text, children = 'Copy', ...props }: { text: string } & Omit<ButtonProps, 'onClick'>) {
  const { run } = useAction(), [ok, set] = useState(false)
  return <Button {...props} onClick={async () => { if (await run(() => copyText(text))) { set(true); setTimeout(() => set(false), 1600) } }}>{ok ? <CheckIcon /> : <CopyIcon />}<span aria-live="polite">{ok ? 'Copied' : children}</span></Button>
}
export const Code = ({ children }: { children: string }) => <pre className="overflow-x-auto rounded-control border bg-code px-3 py-2.5 font-mono text-small whitespace-pre-wrap [overflow-wrap:anywhere]"><code>{children}</code></pre>
