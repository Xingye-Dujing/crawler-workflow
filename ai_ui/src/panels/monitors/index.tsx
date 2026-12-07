/* Run monitors: the armed rules and the deliveries they produced. */
import { MonitorsPanel } from '../../Monitors'
import type { PanelProps } from '../../shell/types'

export default function MonitorsSurface({ session, monitors, shell }: PanelProps) {
  return (
    <MonitorsPanel session={session} controller={monitors} onClose={() => shell.open('chat')} />
  )
}
