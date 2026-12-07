/* A confirmation the island can answer itself when the host page has no dialog shell.
 *
 * The product page lends `showDialog`; the standalone `/ai2` preview does not. Keeping the pending
 * request here (not in React state) lets `host.ts` ask for a yes/no without importing the UI, and
 * `ConfirmHost` draw it with the same dialog component the panel already uses.
 */
export type ConfirmRequest = { message: string; resolve: (answer: boolean) => void }

let pending: ConfirmRequest | null = null
const listeners = new Set<() => void>()

function changed(): void {
  for (const listener of listeners) listener()
}

export function askConfirm(message: string): Promise<boolean> {
  // A second request would otherwise hang the first one forever: settle it as "no".
  pending?.resolve(false)
  return new Promise((resolve) => {
    pending = { message, resolve }
    changed()
  })
}

export function pendingConfirm(): ConfirmRequest | null {
  return pending
}

export function settleConfirm(answer: boolean): void {
  const request = pending
  if (!request) return
  pending = null
  request.resolve(answer)
  changed()
}

export function subscribeConfirm(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}
