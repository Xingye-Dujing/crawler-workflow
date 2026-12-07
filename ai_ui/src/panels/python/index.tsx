/* The saved Python script library. */
import { StudioSection } from '../studio/sections'
import type { PanelProps } from '../../shell/types'

export default function PythonPanel({ session }: PanelProps) {
  return <StudioSection session={session} section="python" params={{}} />
}
