import { createContext, useContext } from 'react'

import type { Session } from './useAiSession'

export const SessionContext = createContext<Session | null>(null)

export function useSession(): Session {
  const session = useContext(SessionContext)
  if (!session) throw new Error('useSession must be inside SessionContext.Provider')
  return session
}

/** A skill or plugin artifact opens the studio with its payload already in the editor. */
export type StudioPreset = {
  tab: 'skills' | 'plugins' | 'python'
  skill?: Record<string, unknown>
  manifest?: string
}

export const StudioContext = createContext<(preset: StudioPreset) => void>(() => {})

export function useStudio(): (preset: StudioPreset) => void {
  return useContext(StudioContext)
}
