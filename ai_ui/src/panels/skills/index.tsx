/* Built-in and user skills: the studio's skills section, now its own panel. */
import { StudioSection } from '../studio/sections'
import type { PanelProps } from '../../shell/types'

export default function SkillsPanel({ session, params }: PanelProps) {
  return <StudioSection session={session} section="skills" params={params} />
}
