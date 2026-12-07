/* Provider, model, key, spend and context scope as a panel, not a modal. */
import { SettingsPanel } from '../../Settings'
import type { PanelProps } from '../../shell/types'

export default function SettingsSurface({ session, shell }: PanelProps) {
  return (
    <div data-slot="panel-settings" className="h-full">
      <SettingsPanel session={session} inline onClose={() => shell.open('chat')} />
    </div>
  )
}
