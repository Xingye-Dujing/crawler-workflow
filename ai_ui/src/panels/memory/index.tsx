/* What the user asked the assistant to remember. */
import { StudioSection } from '../studio/sections'
import type { PanelProps } from '../../shell/types'

export default function MemoryPanel({ session }: PanelProps) {
  return <StudioSection session={session} section="memory" params={{}} />
}
