/* The always-on activity line and the in-message waiting indicator.
 *
 * Both read one derived Activity (see activity.ts): the panel never keeps a second status table,
 * and the line is what keeps a long generation from looking stuck while the thread is silent.
 */
import { ThinkingIndicator } from '@/components/assistant-ui/elements/thinking-indicator'

import { activeActivity, activityLabel, type Activity } from './activity'
import { t } from './i18n'
import { useSession } from './session-context'

/** Above the composer: names the current work for the whole time a turn runs. */
export function ActivityLine() {
  const session = useSession()
  const live = activeActivity(session.items)
  if (!session.running) return null
  // A running turn always has a line, even before its first block arrives.
  const activity: Activity = live ?? { key: 'ai.activity.thinking' }
  const label = session.stopping ? t('ai.stopping') : activityLabel(activity)
  const total = Number(activity.total || 0)
  const percent = total > 0 ? Math.min(100, Math.round((Number(activity.done || 0) / total) * 100)) : 0
  return (
    <div
      data-slot="ai-activity-line"
      className="aui-enter-soft text-muted-foreground flex min-w-0 items-center gap-2 px-1 text-[11px]"
    >
      <ThinkingIndicator label={label} className="min-w-0 flex-1 gap-1.5 text-[11px]" />
      {total > 0 ? (
        <span
          aria-hidden
          className="bg-foreground/10 relative h-0.5 w-16 shrink-0 overflow-hidden rounded-full"
        >
          <span
            className="bg-foreground/45 absolute inset-y-0 start-0 transition-[width] duration-(--motion-dur-space) ease-[var(--motion-ease-out)] motion-reduce:transition-none"
            style={{ width: `${percent}%` }}
          />
        </span>
      ) : null}
      {activity.note ? (
        <span className="text-muted-foreground/80 min-w-0 max-w-48 truncate">{activity.note}</span>
      ) : null}
    </div>
  )
}

/** The waiting mark inside the running message: the same words as the line above the composer. */
export function ActivityIndicator() {
  const session = useSession()
  const activity = activeActivity(session.items)
  return <ThinkingIndicator data-slot="ai-activity-indicator" label={activityLabel(activity)} />
}
