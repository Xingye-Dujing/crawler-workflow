/* The React view of the contribution tables: a panel that loads contributes, and the shell
 * re-renders once because this counter moved. */
import { useSyncExternalStore } from 'react'

import { contributionsVersion, subscribeContributions } from './contributions'

export function useContributions(): number {
  return useSyncExternalStore(subscribeContributions, contributionsVersion, contributionsVersion)
}
