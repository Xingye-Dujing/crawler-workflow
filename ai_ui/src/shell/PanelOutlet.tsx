/* Resolve one panel's renderer and draw it. Three renderer kinds, one rule: an id with no
 * implementation is a named failure, never a fallback to some other panel.
 *
 * A client panel is a local ES module. While it is mounted, the commands/previews/tool cards it
 * exports are registered in the island's contribution tables; unmounting takes exactly those back.
 */
import { Suspense, lazy, useEffect, useMemo } from 'react'
import type { ComponentType } from 'react'

import { t } from '../i18n'
import { registerClientModule, type PanelClientModule } from './contributions'
import { PanelHealth } from './PanelHealth'
import { SchemaPanel } from './SchemaPanel'
import { panelLoader } from './registry'
import type { PanelEntry } from './boot'
import type { PanelProps } from './types'

function clientComponent(url: string): ComponentType<PanelProps> {
  return lazy(async () => {
    /* A local client half is a plain ES module served by the panel host; the URL is data from the
       boot map, so the import must stay runtime (no bundling, no path rewriting). */
    const module = (await import(/* @vite-ignore */ url)) as { default?: ComponentType<PanelProps> }
    if (!module.default) throw new Error(`panel client ${url} has no default export`)
    return { default: module.default }
  })
}

export function PanelOutlet({ entry, ...props }: { entry: PanelEntry } & Omit<PanelProps, 'entry'>) {
  const placement = entry.placements.find((item) => item.host === 'island') || entry.placements[0]
  const renderer = placement?.renderer || 'schema'
  const loader = panelLoader(entry.id)
  const Component = useMemo(() => {
    if (renderer === 'client') return entry.client ? clientComponent(entry.client) : null
    if (renderer === 'schema') return null
    return loader ? lazy(loader) : null
  }, [renderer, entry.client, loader])

  useEffect(() => {
    if (renderer !== 'client' || !entry.client) return undefined
    let dispose = () => {}
    let live = true
    void import(/* @vite-ignore */ entry.client)
      .then((module) => {
        if (!live) return
        try {
          dispose = registerClientModule(entry.id, module as PanelClientModule)
        } catch (failure) {
          // A refused contribution must not take the panel down; its reason is in the console.
          console.warn('panel contributions refused:', (failure as Error).message)
        }
      })
      .catch(() => undefined)
    return () => {
      live = false
      dispose()
    }
  }, [entry.id, entry.client, renderer])

  if (entry.withheld) return <PanelHealth entry={entry} />
  if (renderer === 'schema') return <SchemaPanel entry={entry} params={props.params} />
  if (!Component) return <PanelHealth entry={entry} reason="renderer_missing" />
  return (
    <Suspense fallback={<p className="text-muted-foreground p-4 text-[12px]">{t('panel.loading')}</p>}>
      <Component entry={entry} {...props} />
    </Suspense>
  )
}
