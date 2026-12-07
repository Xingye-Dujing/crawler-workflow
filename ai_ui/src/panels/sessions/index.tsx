/* The conversation list, as the shell's side surface. */
import { ArchivedSessions } from '../../ArchivedSessions'
import { ThreadList } from '../../components/assistant-ui/elements/thread-list.aui'
import type { PanelProps } from '../../shell/types'

export default function SessionsPanel(_props: PanelProps) {
  return (
    <div data-slot="panel-sessions" className="flex min-h-0 flex-col gap-2">
      <ThreadList />
      <ArchivedSessions />
    </div>
  )
}
