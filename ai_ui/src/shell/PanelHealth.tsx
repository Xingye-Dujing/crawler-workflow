/* A panel that cannot draw says why, by name. Never a blank surface. */
import { t } from '../i18n'
import type { PanelEntry } from './boot'

export function PanelHealth({
  entry,
  reason,
  onRetry,
}: {
  entry: PanelEntry
  reason?: string
  onRetry?: () => void
}) {
  const why = reason || entry.health.reason || entry.health.state || 'failed'
  return (
    <div
      data-slot="panel-health"
      className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center"
    >
      <p className="text-[13px] font-medium">{entry.title || t(entry.title_key)}</p>
      <p className="text-muted-foreground max-w-sm text-[12px] leading-5">
        {t(`panel.health.${why}`, { detail: entry.health.detail || '' })}
      </p>
      {onRetry ? (
        <button
          type="button"
          className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]"
          onClick={onRetry}
        >
          {t('panel.retry')}
        </button>
      ) : null}
    </div>
  )
}
