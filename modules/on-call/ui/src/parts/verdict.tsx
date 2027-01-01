import { cx } from '../lib/cx'
import { isOpen } from '../lib/alerts'
import type { TimelineRow } from '../lib/types'

type V = Pick<TimelineRow, 'verdict' | 'state' | 'lead'>
/** On the strip there is no room for a word: colour says how serious, shape says which. */
const SHAPE: Record<string, string> = {
  real: 'h-4 w-2 rounded-[2px] bg-bad', unsure: 'size-2.5 rotate-45 rounded-[2px] bg-warn', known: 'size-2.5 rounded-[2px] bg-ok', noise: 'size-2 rounded-full bg-ok',
  recovered: 'size-3 rounded-full border-3 border-ok', open: 'h-4 w-2 rounded-[2px] border-2 border-blue', none: 'size-2.5 rounded-[2px] bg-dim',
}
export const glyphOf = (a: V) => a.verdict && a.verdict in SHAPE ? a.verdict : !a.verdict && isOpen(a) ? 'open' : 'none'
export const Glyph = ({ kind }: { kind: string }) => <span aria-hidden className={cx('inline-block shrink-0 forced-color-adjust-none', SHAPE[kind] ?? SHAPE.none)} />
