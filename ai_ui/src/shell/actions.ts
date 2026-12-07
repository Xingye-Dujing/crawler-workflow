/* The panel action door: a click becomes an operation call, and the server owns the gate.
 *
 * Nothing here decides permission, approval or audit: `/api/panels/<id>/call` checks that the
 * panel declares the operation, that the operation needs nothing the panel did not declare, and
 * then runs it through the one operation registry. A destructive call carries the user's
 * confirmation as `confirm`, never as a client-side bypass.
 */
import { productJson } from '../api'

export async function callPanel<T = Record<string, unknown>>(
  panelId: string,
  operation: string,
  args: Record<string, unknown> = {},
  confirm = false,
): Promise<T> {
  const answer = await productJson<{ ok: boolean; result: T }>(
    `/api/panels/${encodeURIComponent(panelId)}/call`,
    { method: 'POST', body: JSON.stringify({ operation, args, confirm }) },
  )
  return answer.result
}
