/* Resolve one panel's renderer and draw it. Three renderer kinds, one rule: an id with no
 * implementation is a named failure, never a fallback to some other panel.
 *
 * A client panel is a local ES module. While it is mounted, the commands/previews/tool cards it
 * exports are registered in the island's contribution tables; unmounting takes exactly those back.
 */
import { Component, Suspense, lazy, useEffect, useMemo } from 'react'
import type { ComponentType, ReactNode } from 'react'

import { productUrl } from '../api'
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
       boot map, so the import must stay runtime (no bundling). `productUrl` keeps the page's
       subpath (`/crawler`) on it, which a root-absolute `/api/...` would lose. */
    const module = (await import(/* @vite-ignore */ productUrl(url))) as { default?: ComponentType<PanelProps> }
    if (!module.default) throw new Error(`panel client ${url} has no default export`)
    return { default: module.default }
  })
}

/** A panel render that throws must not take the island down with it (a client module or a data
 *  payload the host did not expect). The failed panel draws its own named health card. */
class PanelBoundary extends Component<
  { entry: PanelEntry; reason: string; children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (this.state.failed) return <PanelHealth entry={this.props.entry} reason={this.props.reason} />
    return this.props.children
  }
}

export function PanelOutlet({
  entry,
  visible = true,
  ...props
}: { entry: PanelEntry; visible?: boolean } & Omit<PanelProps, 'entry'>) {
  const placement = entry.placements.find((item) => item.host === 'island') || entry.placements[0]
  const renderer = placement?.renderer || 'schema'
  const loader = panelLoader(entry.id)
  const Component = useMemo(() => {
    if (renderer === 'client') return entry.client ? clientComponent(entry.client) : null
    if (renderer === 'schema') return null
    return loader ? lazy(loader) : null
  }, [renderer, entry.client, loader])

  useEffect(() => {
    /* A withheld panel draws a health card; its module must not register commands, previews or
       tool cards while the pack is off (a mount is not consent: the capability gate is). A panel
       the shell keeps mounted but hides is not open either: only the visible surface contributes,
       which is exactly what the previous unmount gave us without losing the panel's draft state. */
    if (!visible || entry.withheld || renderer !== 'client' || !entry.client) return undefined
    let dispose = () => {}
    let live = true
    void import(/* @vite-ignore */ productUrl(entry.client))
      .then((module) => {
        if (!live) return
        try {
          dispose = registerClientModule(entry.id, module as PanelClientModule)
        } catch (failure) {
          // A refused contribution must not take the panel down; its reason is in the console.
          console.warn('panel contributions refused:', (failure as Error).message)
        }
      })
      .catch((failure) => {
        // One attributed line; the panel draws its own health card when its component fails.
        console.warn('panel client not loaded:', (failure as Error).message)
      })
    return () => {
      live = false
      dispose()
    }
  }, [entry.id, entry.client, entry.withheld, renderer, visible])

  if (entry.withheld) return <PanelHealth entry={entry} />
  if (renderer === 'schema') {
    return (
      <PanelBoundary key={entry.id} entry={entry} reason="failed">
        <SchemaPanel entry={entry} params={props.params} />
      </PanelBoundary>
    )
  }
  if (!Component) return <PanelHealth entry={entry} reason="renderer_missing" />
  return (
    <PanelBoundary key={entry.id} entry={entry} reason="client_failed">
      <Suspense fallback={<p className="text-muted-foreground p-4 text-[12px]">{t('panel.loading')}</p>}>
        <Component entry={entry} {...props} />
      </Suspense>
    </PanelBoundary>
  )
}
