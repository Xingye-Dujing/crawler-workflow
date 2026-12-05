import { createContext, useContext } from 'react'

import type { Session } from './useAiSession'

export const SessionContext = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession must be inside SessionContext.Provider')
  return session
}
