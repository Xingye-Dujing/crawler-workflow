/* The working folder a conversation may read and write. The picker keeps its own dialog; this
 * panel is the rail's entry to it, so the header no longer carries a second copy of the chip. */
import { WorkspacePicker } from '../../WorkspacePicker'
import type { PanelProps } from '../../shell/types'
import { t } from '../../i18n'

export default function WorkspacePanel({ session }: PanelProps) {
  return (
    <div data-slot="panel-workspace" className="flex h-full flex-col items-start gap-3 p-4">
      <div>
        <p className="text-[13px] font-medium">{t('ai.workspace.title')}</p>
        <p className="text-muted-foreground text-[11px]">{t('ai.workspace.hint')}</p>
      </div>
      <WorkspacePicker session={session} />
    </div>
  )
}
