export const cx = (...x: (string | false | null | undefined)[]) => x.filter(Boolean).join(' ')
