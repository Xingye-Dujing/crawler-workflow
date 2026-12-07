/* What a panel renderer receives. A panel asks the shell to open another surface or to change the
 * side slot; it never imports the shell store itself, so a renderer stays replaceable. */
import type { Session } from '../useAiSession'
import type { MonitorsController } from '../Monitors'
import type { PanelEntry } from './boot'
import type { PanelParams } from './store'

export type PanelActions = {
  open: (id: string, params?: PanelParams) => void
  toggleSide: (id: string) => void
}

export type PanelProps = {
  session: Session
  entry: PanelEntry
  params: PanelParams
  shell: PanelActions
  monitors: MonitorsController
}
