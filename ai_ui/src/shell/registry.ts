/* Panel renderers are directory entries, not a second list: `panels/<id>/index.tsx` is the panel's
 * island half, and the manifest's renderer id must equal the directory. An id with no module is a
 * named failure in the outlet, never a silent fallback to the first panel. */
import type { ComponentType } from 'react'

import type { PanelProps } from './types'

type Loader = () => Promise<{ default: ComponentType<PanelProps> }>

const modules = import.meta.glob('../panels/*/index.tsx') as Record<string, Loader>

export function panelLoader(id: string): Loader | null {
  return modules[`../panels/${id}/index.tsx`] || null
}
