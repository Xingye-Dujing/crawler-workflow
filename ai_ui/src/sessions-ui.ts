/* The session sidebar's shared UI state: which folder groups are folded, and how to change it.
 *
 * A context because the move dialog is rendered by a row's menu while the fold lives on the list;
 * the row only reports the group its conversation moved into. */
import { createContext, useContext } from 'react'

export type SessionsUi = {
  collapsed: ReadonlySet<string>
  toggle: (key: string) => void
  expand: (key: string) => void
}

export const SessionsUiContext = createContext<SessionsUi | null>(null)

export function useSessionsUi(): SessionsUi {
  const ui = useContext(SessionsUiContext)
  if (!ui) throw new Error('thread list components must be inside ThreadList')
  return ui
}
