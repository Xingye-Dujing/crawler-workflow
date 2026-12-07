/* Installed packs: the studio's plugin section, now its own panel. */
import { StudioSection } from '../studio/sections'
import type { PanelProps } from '../../shell/types'

export default function PluginsPanel({ session, params }: PanelProps) {
  return <StudioSection session={session} section="plugins" params={params} />
}
