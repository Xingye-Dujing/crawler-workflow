/* The one HTTP door between the panel and the harness.
 *
 * The panel knows routes, never the wire shape of a provider: /api/ai/ws already reduces every
 * provider to the same event names, and /turns/<id>/events replays them by seq. A rejected call
 * carries the server's own sentence, so the UI never invents an error code.
 */
export const AI_BASE = '/api/ai/ws'

/** The page's own deployment prefix: ``''`` at the root, ``/crawler`` behind the reverse proxy.
 *
 *  ``app.js`` already prefixes every `/api/...` fetch it owns, so this is only for URLs the browser
 *  follows on its own — a stylesheet, an image, an iframe, an EventSource or a `window.open`.
 *  Piping those through the fetch wrapper would double the prefix. The standalone preview has no
 *  `__CRAWLER_BASE__`, so the address bar is the fallback. */
export function pageBase(): string {
  const declared = (globalThis as { __CRAWLER_BASE__?: string }).__CRAWLER_BASE__
  if (typeof declared === 'string') return declared
  if (typeof location === 'undefined') return ''
  const path = location.pathname
  return path === '/crawler' || path.startsWith('/crawler/') ? '/crawler' : ''
}

/** A server path as a URL the browser itself fetches (not the prefixed `/api` fetch wrapper). */
export function productUrl(path: string): string {
  return path.startsWith('/') ? pageBase() + path : path
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly key = '',
    readonly status = 0,
  ) {
    super(message)
  }
}

type Json = Record<string, unknown>

async function parse(response: Response): Promise<Json> {
  let payload: Json = {}
  try {
    payload = (await response.json()) as Json
  } catch {
    // A non-JSON body keeps the status sentence.
  }
  if (!response.ok || payload.ok === false) {
    const message = String(payload.error || payload.message || response.statusText || `HTTP ${response.status}`)
    throw new ApiError(message, String(payload.key || ''), response.status)
  }
  return payload
}

async function request(url: string, init?: RequestInit): Promise<Json> {
  const headers = new Headers(init?.headers)
  if (init?.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch(url, { ...init, headers })
  return parse(response)
}

export async function json<T = Json>(path: string, init?: RequestInit): Promise<T> {
  return (await request(AI_BASE + path, init)) as T
}

export function post<T = Json>(path: string, body?: unknown): Promise<T> {
  return json<T>(path, { method: 'POST', body: JSON.stringify(body ?? {}) })
}

export function del<T = Json>(path: string): Promise<T> {
  return json<T>(path, { method: 'DELETE' })
}

/** The product's own routes (a chart render): the same door without the AI prefix. */
export function productPost<T = Json>(path: string, body?: unknown): Promise<T> {
  return request(path, { method: 'POST', body: JSON.stringify(body ?? {}) }) as Promise<T>
}

/** Any product JSON route (the panel map, the layout): one door, the same error envelope. */
export async function productJson<T = Json>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)) as T
}

export function productPatch<T = Json>(path: string, body: unknown): Promise<T> {
  return productJson<T>(path, { method: 'PATCH', body: JSON.stringify(body) })
}

/** A conversation as one static page: the browser opens it, the server never scripts it. */
export function exportPageUrl(conversationId: string): string {
  return productUrl(`${AI_BASE}/conversations/${encodeURIComponent(conversationId)}/export?format=html`)
}

/** One line of a preview walkthrough; ``action`` is add/change/remove/wire/info. */
export type PreviewStep = { title: string; detail: string; action: string }

export type ArtifactPreview = {
  kind: string
  title: string
  summary: string
  steps: PreviewStep[]
  warnings: string[]
}

/** What applying this artifact would change, answered by the server; ``current`` is the canvas. */
export async function previewArtifact(
  kind: string,
  payload: Record<string, unknown>,
  current?: Record<string, unknown> | null,
): Promise<ArtifactPreview> {
  const answer = await post<{ preview: ArtifactPreview }>('/artifacts/preview', { kind, payload, current: current ?? null })
  return answer.preview
}

export type WireEvent = { type: string; [key: string]: unknown }

/** The WHATWG framing the classic decoder uses: data lines join, a blank line dispatches. */
function frames(buffer: string): { frames: string[]; rest: string } {
  const out: string[] = []
  let rest = buffer
  for (;;) {
    const boundary = /\r?\n\r?\n/.exec(rest)
    if (!boundary) break
    out.push(rest.slice(0, boundary.index))
    rest = rest.slice(boundary.index + boundary[0].length)
  }
  return { frames: out, rest }
}

function dispatch(raw: string, onEvent: (event: WireEvent) => void) {
  const data = raw
    .split(/\r?\n/)
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).replace(/^ /, ''))
    .join('\n')
  if (!data) return
  try {
    onEvent(JSON.parse(data) as WireEvent)
  } catch {
    // A malformed frame is a broken stream, not a reason to kill the turn.
  }
}

async function consume(response: Response, onEvent: (event: WireEvent) => void, signal?: AbortSignal) {
  if (!response.body) return
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parsed = frames(buffer)
    buffer = parsed.rest
    for (const frame of parsed.frames) dispatch(frame, onEvent)
    if (signal?.aborted) break
  }
  buffer += decoder.decode()
  if (buffer.trim()) dispatch(buffer, onEvent)
}

export async function streamPost(path: string, body: unknown, onEvent: (event: WireEvent) => void, signal?: AbortSignal) {
  const response = await fetch(AI_BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok) {
    await parse(response)
    return
  }
  // A proxy may answer the same call as one JSON envelope (the server's `stream=0` shape) instead of
  // an event stream. Read THAT body: re-posting with `stream=0` to learn the same thing started a
  // second turn, because these routes are not idempotent.
  const type = (response.headers.get('Content-Type') || '').toLowerCase()
  if (type.includes('application/json')) {
    const payload = (await parse(response)) as { events?: WireEvent[] }
    for (const event of payload.events ?? []) onEvent(event)
    return
  }
  await consume(response, onEvent, signal)
}

export async function streamGet(path: string, onEvent: (event: WireEvent) => void, signal?: AbortSignal) {
  const response = await fetch(AI_BASE + path, { headers: { Accept: 'text/event-stream' }, signal })
  if (!response.ok) {
    await parse(response)
    return
  }
  await consume(response, onEvent, signal)
}
