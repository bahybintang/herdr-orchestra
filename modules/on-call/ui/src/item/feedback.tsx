import { useState } from 'react'
import { api } from '../lib/api'
import type { AlertFull } from '../lib/types'
import { useAction } from '../lib/use-action'
import { Button } from '../parts/controls'
import { cx } from '../lib/cx'

const ANSWERS = [['right', 'Right'], ['wrong', 'Wrong'], ['should_have_called', 'Should have paged me'], ['should_not_have_called', 'Should not have paged me']] as const
/** One click saves; a note can follow. It reads the saved answer once, so a later poll never touches what is being typed. */
export function Feedback({ alert: a }: { alert: AlertFull }) {
  const [value, setValue] = useState(a.feedback ?? ''), [saved, setSaved] = useState(a.feedback_note === 'closed as proposed' ? '' : a.feedback_note ?? ''), [note, setNote] = useState(saved), { busy, run } = useAction(), byYou = a.feedback === 'right' && a.feedback_note === 'closed as proposed'
  const send = (v: string, text: string) => void run(() => api('/api/feedback', { id: a.id, value: v, note: text.trim() }), 'Your opinion is saved.').then(ok => { if (ok) { setValue(v); setSaved(text) } })
  return <section className="space-y-2.5">
    <div><h3 className="font-semibold">{a.paged ? 'Was this page right?' : 'Was this right?'}</h3><p className="text-small text-muted">{byYou ? 'Counted as right, because you closed it as proposed. You can change it.' : 'Later investigations read your answer.'}</p></div>
    <div role="group" aria-label="Your opinion" className="flex flex-wrap gap-2">{ANSWERS.map(([v, text]) => <Button key={v} aria-pressed={v === value} off={busy} className={cx(v === value && 'border-accent! text-blue!')} onClick={() => send(v, note)}>{text}</Button>)}</div>
    {value && <form className="max-w-[72ch] space-y-2" onSubmit={e => { e.preventDefault(); send(value, note) }}><textarea aria-label="Note for next time" placeholder="Note for next time, if you like" rows={2} maxLength={1000} value={note} onChange={e => setNote(e.target.value)} className="field block py-1.5" />{note !== saved && <Button type="submit" kind="line" busy={busy}>Save note</Button>}</form>}
  </section>
}
