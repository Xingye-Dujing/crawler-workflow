/* Resolve one panel's renderer and draw it. The renderer id is the panel id, and its module lives
 * at `panels/<id>/index.tsx`; a missing pair is a named failure, never a fallback. */
import { Suspense, lazy, useMemo } from 'react'

import { t } from '../i18n'
import { PanelHealth } from './PanelHealth'
import { panelLoader } from './registry'
import type { PanelEntry } from './boot'
import type { PanelProps } from './types'

export function PanelOutlet({ entry, ...props }: { entry: PanelEntry } & Omit<PanelProps, 'entry'>) {
  const loader = panelLoader(entry.id)
  const Component = useMemo(() => (loader ? lazy(loader) : null), [loader])
  if (entry.withheld) return <PanelHealth entry={entry} />
  if (!Component) return <PanelHealth entry={entry} reason="renderer_missing" />
  return (
    <Suspense fallback={<p className="text-muted-foreground p-4 text-[12px]">{t('panel.loading')}</p>}>
      <Component entry={entry} {...props} />
    </Suspense>
  )
}
