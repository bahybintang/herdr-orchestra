export class ApiError extends Error {
  /** lost: no answer at all. auth: the phone session has ended. */
  constructor(message: string, readonly lost = false, readonly auth = false) { super(message) }
}

export async function api<T = { ok?: true }>(path: string, body?: unknown, wait = 20): Promise<T> {
  let r: Response
  try {
    r = await fetch(path, { signal: AbortSignal.timeout(wait * 1000), ...(body !== undefined && { method: 'POST', headers: { 'X-Oncall': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) })
  } catch (e) { throw new ApiError((e as Error).name === 'TimeoutError' ? `The agent did not answer in ${wait} seconds.` : 'The agent cannot be reached.', true) }
  if (r.status === 401) throw new ApiError('Your session has ended. Reload the page and enter the password.', false, true)
  let j: (T & { error?: string }) | null
  try { j = await r.json() } catch { throw new ApiError(`The agent sent an answer that cannot be read (${r.status}).`) }
  if (!r.ok || j?.error) throw new ApiError(j?.error ?? `The agent answered with status ${r.status}.`)
  return j as T
}
