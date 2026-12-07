/* Installed packs: what each pack contributed and why a panel is unavailable, above the
 * install/enable/uninstall editor. Both halves read the server: the boot map for health, the
 * plugin routes for the ledger. */
import { t } from '../../i18n'
import { usePanelStore } from '../../shell/store'
import type { PanelProps } from '../../shell/types'
import { StudioSection } from '../studio/sections'

export default function PluginsPanel({ session, params }: PanelProps) {
  const boot = usePanelStore((state) => state.boot)
  const installed = (boot?.entries || []).filter((entry) => entry.owner !== 'builtin')
  return (
    <div data-slot="panel-plugins" className="flex h-full min-h-0 flex-col">
      {installed.length ? (
        <section className="border-border flex shrink-0 flex-col gap-1 border-b p-2">
          {installed.map((entry) => {
            const why = entry.health.reason || entry.health.state
            return (
              <div key={entry.id} className="flex items-center gap-2 text-[11px]">
                <span className="min-w-0 flex-1 truncate">{entry.title || t(entry.title_key)}</span>
                <span className="text-muted-foreground shrink-0 font-mono text-[10px]">{entry.owner}</span>
                <span
                  className={
                    'shrink-0 ' +
                    (entry.health.state === 'active' ? 'text-muted-foreground' : 'text-destructive')
                  }
                  title={entry.health.detail || ''}
                >
                  {t(`panel.health.${why}`, { detail: entry.health.detail || '' })}
                </span>
              </div>
            )
          })}
        </section>
      ) : null}
      <div className="min-h-0 flex-1 overflow-y-auto">
        <StudioSection session={session} section="plugins" params={params} />
      </div>
    </div>
  )
}
