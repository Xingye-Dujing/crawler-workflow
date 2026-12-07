/* The conversation's proposal ledger: an artifact the assistant offered, not a produced file. */
import { StudioSection } from '../studio/sections'
import type { PanelProps } from '../../shell/types'

export default function ArtifactsPanel({ session }: PanelProps) {
  return <StudioSection session={session} section="artifacts" params={{}} />
}
